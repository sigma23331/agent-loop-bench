Implement the Python repository from scratch in `/workspace/django-safedelete` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`django-safedelete` is a Django application library for projects that need to preserve database rows instead of removing them outright. It provides an abstract model base class and matching manager/queryset layer that turn deletion into a configurable lifecycle: records can be masked, cascaded through related safedelete models, restored later, or permanently removed when policy allows.

The primary interface is the Python/Django ORM API. Applications opt in by inheriting from `SafeDeleteModel`, choosing a deletion policy, and using the provided managers to control whether queries return active rows, deleted rows, or both. The package also integrates with Django admin so deleted objects can be listed, highlighted, undeleted, or hard-deleted through confirmation-based admin actions.

Major workflows include:
- **Safe-delete model integration**: add soft-delete state fields and override `save()` / `delete()` behavior on application models.
- **Policy-driven deletion**: choose between soft delete, soft-delete cascade, hard delete, hard delete unless cascading would occur, or no delete.
- **Visibility-aware querying**: use default, all-object, and deleted-only managers/querysets, with lazy query filtering and optional visibility by key field.
- **Recovery and revival**: undelete individual objects or querysets, including cascade restoration for related objects deleted as part of the same operation.
- **Django integration hooks**: configure field names and revival semantics through settings, react to lifecycle events through soft-delete and undelete signals, and expose deleted records in Django admin.

In practice, this repository is best understood as an ORM extension for Django models: it keeps deletion semantics close to normal model usage while adding retention, recovery, and safer handling of relational data.

## Safe-delete model foundation

`SafeDeleteModel` is the abstract Django model base for safedelete-enabled application models. It contributes settings-named deletion state fields, installs visibility-aware managers, and defines the instance lifecycle methods that mask, revive, and validate rows without requiring callers to bypass normal Django model usage.

### Component: Public abstract model contract

#### Class: `safedelete.models.SafeDeleteModel`

**Import Path**: canonical public form `from safedelete.models import SafeDeleteModel`. Safedelete models still inherit from Django's `models.Model`; ordinary model field declarations use Django's separate `from django.db import models` import.

**Signature:**
```python
class SafeDeleteModel(models.Model):
    _safedelete_policy: int = SOFT_DELETE
    objects = SafeDeleteManager()
    all_objects = SafeDeleteAllManager()
    deleted_objects = SafeDeleteDeletedManager()
```

**Behavior and state:**
- `safedelete.models.SafeDeleteModel` is abstract (`Meta.abstract = True`) and is meant to be subclassed by application models.
- The default deletion policy is `SOFT_DELETE` unless a subclass sets `_safedelete_policy` to another supported policy constant.
- Subclasses expose three managers: `objects` for normally visible/non-deleted rows, `all_objects` for all rows, and `deleted_objects` for only masked rows.
- The soft-delete marker field name is `safedelete.config.FIELD_NAME`, derived from `SAFE_DELETE_FIELD_NAME` and defaulting to `deleted`. It is a non-editable nullable indexed `DateTimeField`.
- The cascade marker field name is `safedelete.config.DELETED_BY_CASCADE_FIELD_NAME`, derived from `SAFE_DELETE_CASCADED_FIELD_NAME` and defaulting to `deleted_by_cascade`. It is a non-editable `BooleanField` with default `False`.
- Model logic must use these configured field-name constants rather than hard-coded default names; the configured names control attributes, filters, saves, and uniqueness behavior.
- A subclass may suppress the cascade marker by defining the configured cascade-field attribute as `None` in the class body. In that case the field is absent on that concrete model: filtering by that field fails as a normal missing Django field, and cascade undelete cannot track or automatically restore that model via the cascade flag.

**Compatibility note:** `safedelete.models.SafeDeleteMixin` remains available as a deprecated abstract alias/subclass of `SafeDeleteModel`. Subclasses behave like `SafeDeleteModel`; instantiating through the alias emits `DeprecationWarning` with the message `The SafeDeleteMixin class was renamed SafeDeleteModel`.

### Component: Instance lifecycle methods

#### Method: `safedelete.models.SafeDeleteModel.save`

**Signature:**
```python
def save(self, keep_deleted: bool = False, **kwargs) -> None: ...
```

**Parameters:**
- `keep_deleted`: when `False`, the instance is saved as active; when `True`, an existing delete marker is preserved.
- `**kwargs`: forwarded to Django `Model.save()`, including `using` when supplied.

**Behavior:**
- When `keep_deleted=False`, `save()` always sets the configured delete marker field to `None` and resets the configured cascade marker field to `False` before saving. This clearing happens even if the object was not previously deleted.
- A revival signal is emitted only when all of these are true before the save: `keep_deleted` is false, the configured delete marker field is truthy, and `self.pk` already exists.
- On revival, `post_undelete` is sent after the database save with `sender=self.__class__`, `instance=self`, and `using=kwargs.get('using') or router.db_for_write(self.__class__, instance=self)`.
- Soft-delete internals call this method with `keep_deleted=True` so that masking a row does not immediately clear its delete marker.

#### Method: `safedelete.models.SafeDeleteModel.delete`

**Signature:**
```python
def delete(self, force_policy=None, **kwargs) -> tuple[int, dict[str, int]]: ...
```

**Parameters:**
- `force_policy`: optional policy override for this call. If omitted, the instance `_safedelete_policy` is used.
- `**kwargs`: preserved for the selected policy path and eventual save/delete operations; this includes `using` and cascade-related flags such as `is_cascade`.

**Returns:**
A Django-style `(count, details)` tuple. For a single masked or hard-deleted object, the details dict is keyed by `self._meta.label`, for example `(1, {self._meta.label: 1})`. `NO_DELETE` returns `(0, {})`.

**Behavior:**
- With the default `SOFT_DELETE` policy, calling `safedelete.models.SafeDeleteModel.delete` masks the row rather than physically removing it.
- Known policy values select the corresponding hard-delete, soft-delete, cascade, no-cascade, or no-delete behavior. Unsupported policy values are treated as a no-op and return `(0, {})`; they do not raise `ValueError`.
- If a subclass overrides `delete()`, one public delete request must invoke that override only once, even when policy dispatch performs additional internal work.

#### Method: `safedelete.models.SafeDeleteModel.undelete`

**Signature:**
```python
def undelete(self, force_policy: Optional[int] = None, **kwargs) -> tuple[int, dict[str, int]]: ...
```

**Parameters:**
- `force_policy`: optional undelete policy override for the current object.
- `**kwargs`: forwarded to `save()` and to related undelete calls where applicable.

**Raises:**
- `AssertionError`: raised with no custom message if the configured delete marker field is not truthy when `undelete()` is called.

**Returns and behavior:**
- `safedelete.models.SafeDeleteModel.undelete` restores the current row by calling `save(keep_deleted=False, **kwargs)`.
- It starts its result counter with the current object: `{self._meta.label: 1}`.
- The returned tuple is `(sum_of_counts, plain_dict)`, where per-model counts from related restore operations are merged by summing matching keys.
- If the effective policy is `SOFT_DELETE_CASCADE`, related safedelete instances are recursively undeleted only when they are still deleted and were marked as deleted by cascade. The original `force_policy` is not passed to those related objects; each related object uses its own policy unless separately overridden.

### Component: Uniqueness-related behavior

#### Class method: `safedelete.models.SafeDeleteModel.has_unique_fields`

**Signature:**
```python
@classmethod
def has_unique_fields(cls) -> bool: ...
```

**Returns:**
`True` when the model declares any uniqueness rule relevant to revival-aware writes: non-empty `unique_together`, an unconditional `UniqueConstraint`, or any concrete field whose internal uniqueness flag (`field._unique`) is true. Otherwise returns `False`.

**Observable uniqueness contract:**
`SafeDeleteModel` uniqueness validation must include soft-deleted rows that still exist in the database. When a model class has `all_objects`, validation queries that manager for uniqueness conflicts instead of only the default visible manager, so `validate_unique()` on a new active instance fails if a soft-deleted row already owns the same unique value. This behavior relies on the built-in `all_objects` manager introduced by the base class and must also honor the configured delete marker field name.

## Deletion policy enforcement

`django-safedelete` enforces deletion through policy constants on `SafeDeleteModel` subclasses and through optional `force_policy` overrides on instance and queryset deletion. A policy can soft-mask a row, soft-mask a Django delete graph, hard-delete, hard-delete only when no cascade would occur, or ignore deletion.

### Component: Public policy constants

**Import Paths:**
- Canonical constants source: `from safedelete.config import HARD_DELETE, SOFT_DELETE, SOFT_DELETE_CASCADE, HARD_DELETE_NOCASCADE, NO_DELETE`
- Package-level public re-export: `from safedelete import HARD_DELETE, SOFT_DELETE, SOFT_DELETE_CASCADE, HARD_DELETE_NOCASCADE, NO_DELETE`
- Public model-module import form used by examples: `from safedelete.models import HARD_DELETE_NOCASCADE` (the other policy constants are also present in that module namespace)

```python
HARD_DELETE = 0
SOFT_DELETE = 1
SOFT_DELETE_CASCADE = 2
HARD_DELETE_NOCASCADE = 3
NO_DELETE = 4
```

A `SafeDeleteModel` subclass sets `_safedelete_policy` to choose its default. The inherited default is `SOFT_DELETE`. The soft-delete marker field name and cascade marker field name are settings-backed via `FIELD_NAME` and `DELETED_BY_CASCADE_FIELD_NAME`, so policy behavior must not hard-code `deleted` or `deleted_by_cascade`.

### Component: Instance-level policy dispatch

**Import Path:** `from safedelete.models import SafeDeleteModel`

#### Class: `SafeDeleteModel`

```python
class SafeDeleteModel(models.Model):
    _safedelete_policy: int = SOFT_DELETE

    def delete(self, force_policy=None, **kwargs): ...
    def _delete(self, force_policy: Optional[int] = None, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

`delete()` is the public entry point and delegates to `_delete()` so subclass overrides of `delete()` are entered only once per deletion request. `force_policy`, when not `None`, takes precedence over `_safedelete_policy`; otherwise the model’s own policy is used.

`_delete()` returns a Django-style `(count, details_dict)` tuple. `details_dict` is keyed by Django model labels such as `self._meta.label`. Dispatch rules are:

- `NO_DELETE`: return `(0, {})` and leave the row unmasked and present.
- `SOFT_DELETE`: call `soft_delete_policy_action(**kwargs)`.
- `HARD_DELETE`: call `hard_delete_policy_action(**kwargs)`.
- `HARD_DELETE_NOCASCADE`: call `hard_delete_cascade_policy_action(**kwargs)`.
- `SOFT_DELETE_CASCADE`: call `soft_delete_cascade_policy_action(**kwargs)`.
- Any unsupported policy value also returns `(0, {})` rather than raising.

### Component: Per-policy instance actions

The policy action methods are overridable extension points on `SafeDeleteModel`.

```python
def soft_delete_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
def hard_delete_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
def hard_delete_cascade_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
def soft_delete_cascade_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

#### `SOFT_DELETE`

`soft_delete_policy_action(**kwargs)` sets the configured deleted marker field to the current time, sends `pre_softdelete`, saves with `keep_deleted=True`, sends `post_softdelete`, and returns `(1, {self._meta.label: 1})`. If `is_cascade=True` is supplied, it sets the configured cascade marker field to `True`; that keyword is consumed and must not be forwarded into Django `Model.save()`.

#### `HARD_DELETE`

`hard_delete_policy_action(**kwargs)` physically removes the row using Django’s normal model delete behavior and returns Django’s delete tuple. It accepts `**kwargs` for policy-method signature compatibility, but the hard-delete path does not forward those kwargs into Django’s delete call.

#### `HARD_DELETE_NOCASCADE`

`hard_delete_cascade_policy_action(**kwargs)` hard-deletes only when deleting the object would not cause Django to delete any related object. This gate applies to the full Django delete graph, not only safedelete-enabled children; a non-safedelete `CASCADE` child blocks hard deletion and causes fallback to `SOFT_DELETE`. Relations handled by field updates such as `SET_NULL`, `SET_DEFAULT`, or `SET(...)` may still allow hard deletion. `PROTECT` relations raise Django’s `ProtectedError` on the hard-delete path.

#### `SOFT_DELETE_CASCADE`

`soft_delete_cascade_policy_action(**kwargs)` follows Django’s delete graph broadly enough to handle normal foreign keys, generic relations, self-referential trees, non-safedelete related models, and safedelete subclasses reached through abstract bases. Its observable behavior is:

- Before masking anything, active protected related objects block the operation with `django.db.models.deletion.ProtectedError`.
- The `ProtectedError` message uses the pattern `Cannot delete some instances of model %r because they are referenced through protected foreign keys: %s.` with the deleting class name and protected related class names; the exception’s protected-object argument is the set of still-active protected related objects. Already soft-deleted protected objects are not included in that blocking set.
- Related safedelete-enabled objects whose configured deleted field is currently falsey are soft-deleted before the root object, using `SOFT_DELETE` and cascade marking. Related safedelete objects whose configured deleted field is already truthy are skipped and not counted again.
- The root object is then soft-deleted with `SOFT_DELETE`.
- Non-safedelete related rows are not soft-masked and are not counted as deleted. For Django `SET_NULL`, `SET_DEFAULT`, and `SET(...)` relations, the related field updates are applied after the root soft delete, so pre-softdelete observers still see the original relation value.
- The return value aggregates only rows actually soft-deleted by safedelete policy actions, as `(total_count, details_dict)` keyed by model label.

Supporting helpers named `related_objects` and `can_hard_delete` provide the delete-graph traversal and hard-delete safety decision used by these policies; this ability’s public contract is the policy behavior above.

### Component: Bulk policy enforcement on querysets

**Import Path:** `from safedelete.queryset import SafeDeleteQueryset`

#### Class: `SafeDeleteQueryset`

```python
class SafeDeleteQueryset(query.QuerySet):
    def delete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
    def hard_delete_policy_action(self) -> Tuple[int, Dict[str, int]]: ...
```

`SafeDeleteQueryset.delete(force_policy=None)` deletes only the rows visible in that queryset under the current manager/query visibility rules, unless the queryset itself was built with broader visibility. It returns the same `(total_count, details_dict)` shape as instance deletion.

**Raises:**
- `AssertionError` with exact message `Cannot use 'limit' or 'offset' with delete.` when `self.query.can_filter()` is false, such as after slicing.

**Behavior:**
- `force_policy == NO_DELETE` returns `(0, {})`.
- `force_policy == HARD_DELETE` calls `hard_delete_policy_action()` for a real bulk delete of the queryset’s visible rows.
- Otherwise it iterates through `self.all()`, calls `obj.delete(force_policy=force_policy)` for each row, aggregates returned per-model counters, clears `_result_cache`, and returns the aggregate. When `force_policy is None`, each object uses its own `_safedelete_policy`.
- `delete.alters_data = True` is set for Django data-mutation compatibility; the companion queryset `undelete` method also marks `undelete.alters_data = True`.

`SafeDeleteQueryset.hard_delete_policy_action()` applies safedelete visibility filtering to the query and then delegates to Django’s normal bulk delete, returning Django’s standard delete tuple.

## Undelete and cascade restoration

`django-safedelete` can restore soft-deleted rows through model instances, querysets, and the normal `save()` lifecycle. Restoration clears the configured delete marker, emits the undelete signal, and, for cascade restoration, restores only related safedelete rows that were marked as deleted by the original cascade.

### Component: Instance restore on `SafeDeleteModel`

**Import Path**: `from safedelete.models import SafeDeleteModel`

#### Method: `SafeDeleteModel.undelete`

**Signature:**
```python
def undelete(self, force_policy: Optional[int] = None, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

**Parameters:**
- `force_policy`: optional policy selector for this restore call. The effective undelete policy is the provided truthy value, otherwise `self._safedelete_policy`.
- `**kwargs`: forwarded to `save()` and to recursive child undeletes.

**Returns:**
- `(total_count, per_model_counts)` where `total_count` is the sum of restored rows and `per_model_counts` is a plain `dict` keyed by each model’s `._meta.label`.
- The current object is always counted as one restored row after a successful instance undelete.

**Raises:**
- `AssertionError` with no custom message when the configured deleted field is not truthy, i.e. when the instance is not currently soft-deleted.

**Notes (Logic & Behavior):**
- `undelete()` restores the current instance by saving it with `keep_deleted=False`.
- With `SOFT_DELETE_CASCADE` as the effective root policy, it also performs cascade restoration. The root `force_policy=SOFT_DELETE_CASCADE` controls whether the root performs cascade restoration; recursive related-object calls do not receive that forced policy and therefore use each child object’s own default policy unless separately invoked by that child.
- Cascade restoration considers objects in Django’s delete relationship graph, including generic-relation paths, but restores only related objects that are safedelete-enabled, currently soft-deleted, and marked as deleted by cascade. Non-safedelete related objects are ignored during undelete even if they are present in the relationship graph.
- Rows that were already deleted before the parent cascade are not automatically revived because they are not marked as cascade-deleted.
- All restore checks use the configured safedelete field names, not hard-coded `deleted` or `deleted_by_cascade` names.

### Component: Restore-on-save lifecycle

**Import Path**: `from safedelete.models import SafeDeleteModel`

#### Method: `SafeDeleteModel.save`

**Signature:**
```python
def save(self, keep_deleted=False, **kwargs): ...
```

**Parameters:**
- `keep_deleted` (`bool`, default `False`): when false, a soft-deleted instance is revived as part of saving; when true, the deleted state is preserved.
- `**kwargs`: normal Django `Model.save()` keyword arguments, including `using`.

**Notes (Logic & Behavior):**
- When `keep_deleted=False`, `save()` clears the configured delete marker field and resets the configured cascade marker attribute to `False` before saving.
- `post_undelete` is emitted only when all of these are true: `keep_deleted=False`, the deleted field was truthy before the save, and the instance already had a primary key.
- A model may opt out of cascade-restore tracking by defining the configured cascade marker field name as `None` on the subclass, commonly `deleted_by_cascade = None`. Such models do not have a queryable cascade-marker field, are not automatically restored by a parent’s cascading undelete, and must be undeleted manually if desired.

### Component: Cascade restoration boundaries

The relationship traversal helper used by cascade delete/undelete follows Django’s delete collector graph and can encounter safedelete models, plain Django models, and generic-related objects. For undelete, the public boundary is intentionally narrower: only safedelete-enabled related objects whose delete marker is set and whose cascade marker is true are recursively restored. This boundary prevents unrelated previously-deleted rows and non-safedelete rows from being revived accidentally.

The cascade marker field name comes from `DELETED_BY_CASCADE_FIELD_NAME`, which defaults to `'deleted_by_cascade'` and is configurable through `SAFE_DELETE_CASCADED_FIELD_NAME`. The soft-delete marker field name comes from `FIELD_NAME`, defaulting to `'deleted'` and configurable through `SAFE_DELETE_FIELD_NAME`.

### Component: Bulk restore on querysets

**Import Path**: `from safedelete.queryset import SafeDeleteQueryset`

#### Method: `SafeDeleteQueryset.undelete`

**Signature:**
```python
def undelete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
```

**Parameters:**
- `force_policy`: optional policy override passed to each object as `obj.undelete(force_policy=force_policy)`.

**Returns:**
- `(total_count, per_model_counts)` aggregating the return values from each restored object.

**Raises:**
- `AssertionError` with the exact message `Cannot use 'limit' or 'offset' with undelete.` when the queryset cannot be filtered, such as after slicing.

**Notes (Logic & Behavior):**
- The method iterates only over rows already present in `self.all()`; it does not widen visibility, switch managers, or search deleted rows automatically.
- To bulk-restore hidden rows, call `undelete()` from a queryset that already exposes deleted rows, such as a deleted-only manager queryset.
- If a normal visible queryset contains no soft-deleted rows, bulk undelete restores nothing and returns `(0, {})`.
- After processing, the queryset result cache is cleared.
- `SafeDeleteQueryset.undelete.alters_data = True` is part of the method contract for Django compatibility.

### Component: Undelete signal

**Import Path**: `from safedelete.signals import post_undelete`

#### Signal: `post_undelete`

**Signature:**
```python
post_undelete = ModelSignal(use_caching=True)
```

**Payload:**
- `sender=self.__class__`
- `instance=self`
- `using=<database alias>`

**Notes (Logic & Behavior):**
- The signal is sent after a successful database save that revives a previously soft-deleted object.
- The `using` value is resolved from `kwargs['using']` when supplied to `save()`; otherwise it falls back to `router.db_for_write(self.__class__, instance=self)`.
- Explicit `undelete()` and implicit restore-by-`save()` both use this same signal path.

## Visibility-aware managers and querysets

This ability is the query-facing layer of `django-safedelete`: managers choose whether active, deleted, all, or deleted-only rows are visible, and `safedelete.queryset.SafeDeleteQueryset` preserves that visibility through chaining while providing bulk delete and undelete workflows that reuse model-level safedelete policies.

### Component: Manager-level visibility control

#### Class: `safedelete.managers.SafeDeleteManager`

**Import Path**: canonical repository import is `from safedelete.managers import SafeDeleteManager`. Repository-local tests also import it relatively from `safedelete.managers`; externalized harness metadata may refer to `from managers import SafeDeleteManager`, but the package path is the public form.

**Signature:**
```python
class SafeDeleteManager(models.Manager):
    _safedelete_visibility: int = DELETED_INVISIBLE
    _safedelete_visibility_field: str = 'pk'
    _queryset_class = SafeDeleteQueryset

    def __init__(self, queryset_class: Optional[Type[SafeDeleteQueryset]] = None): ...
```

`queryset_class` may be passed positionally, e.g. `SafeDeleteManager(CustomQuerySet)`, or by keyword. When supplied, returned querysets must be instances of that class so custom queryset methods remain chainable after visibility helpers.

**Methods:**

- **`safedelete.managers.SafeDeleteManager.get_queryset`**
  ```python
  def get_queryset(self) -> models.QuerySet: ...
  ```
  Returns `self._queryset_class(self.model, using=self._db)` and attaches the manager visibility state to the queryset query object using `_safedelete_visibility` and `_safedelete_visibility_field`. Those shared query attributes are the contract consumed by the lazy query-filtering layer.

- **`safedelete.managers.SafeDeleteManager.all`**
  ```python
  def all(self, **kwargs) -> models.QuerySet: ...
  ```
  Accepts optional keyword `force_visibility`. It returns a fresh queryset from `get_queryset()` rather than calling queryset `.all()`. If `force_visibility` is not `None`, the returned query receives `_safedelete_force_visibility = force_visibility`. This keyword is required for reverse FK and M2M related managers, where callers can use forms such as `parent.children.all(force_visibility=DELETED_VISIBLE)` even though `all_objects` / `deleted_objects` are not available on the related manager.

- **`safedelete.managers.SafeDeleteManager.all_with_deleted`**
  ```python
  def all_with_deleted(self) -> models.QuerySet: ...
  ```
  Equivalent to `self.all(force_visibility=DELETED_VISIBLE)`. It includes active and soft-deleted rows and preserves the configured/custom queryset class.

- **`safedelete.managers.SafeDeleteManager.deleted_only`**
  ```python
  def deleted_only(self) -> models.QuerySet: ...
  ```
  Equivalent to `self.all(force_visibility=DELETED_ONLY_VISIBLE)`. It returns only soft-deleted rows and preserves the configured/custom queryset class and its methods.

- **`safedelete.managers.SafeDeleteManager.update_or_create`**
  ```python
  def update_or_create(self, defaults=None, **kwargs) -> Tuple[models.Model, bool]: ...
  ```
  Safedelete-aware variant of Django’s `update_or_create()`. It first attempts revival when the model has unique fields, when `pk` is present in `kwargs`, or when the concrete primary-key field name is present in `kwargs`. The revival lookup searches `all_with_deleted()`, filters by the same lookup kwargs, restricts to rows whose configured delete marker (`FIELD_NAME`) is not `None`, and uses the first match. A found row is revived only when its `_safedelete_policy` is in `SafeDeleteManager.get_soft_delete_policies()` (`SOFT_DELETE` or `SOFT_DELETE_CASCADE`). Revival clears `FIELD_NAME` and saves the object before delegating to Django’s normal `update_or_create`, so `defaults` are still applied to the revived row. Returns `(obj, created)`: revived rows normally report `created is False`, unless setting `SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED=True` changes that boolean to `True`.

- **`get_soft_delete_policies`**
  ```python
  @staticmethod
  def get_soft_delete_policies(): ...
  ```
  Returns `[SOFT_DELETE, SOFT_DELETE_CASCADE]`.

`SafeDeleteAllManager` and `SafeDeleteDeletedManager` are `SafeDeleteManager` variants used by `SafeDeleteModel.all_objects` and `SafeDeleteModel.deleted_objects`; they set `_safedelete_visibility` to `DELETED_VISIBLE` and `DELETED_ONLY_VISIBLE` respectively.

### Component: Queryset chaining and bulk lifecycle operations

#### Class: `safedelete.queryset.SafeDeleteQueryset`

**Import Path**: canonical import is `from safedelete.queryset import SafeDeleteQueryset`. Because `safedelete.managers` imports it, `from safedelete.managers import SafeDeleteQueryset` is also usable in repository code.

**Signature:**
```python
class SafeDeleteQueryset(query.QuerySet):
    def __init__(
        self,
        model: Optional[Type[models.Model]] = None,
        query: Optional[SafeDeleteQuery] = None,
        using: Optional[str] = None,
        hints: Optional[Dict[str, models.Model]] = None,
    ): ...
```

When `query` is `None`, construction must leave `self.query` as a `SafeDeleteQuery(self.model)` so safedelete visibility can be applied lazily by normal queryset evaluation.

**Methods:**

- **`safedelete.queryset.SafeDeleteQueryset.as_manager`**
  ```python
  @classmethod
  def as_manager(cls): ...
  ```
  Returns a `SafeDeleteManager`-compatible manager built from the queryset subclass. The returned manager is an instance of `SafeDeleteManager`, has `_built_with_as_manager = True`, and does not expose an `as_manager` attribute. Observable Django integration: `as_manager.queryset_only = True`.

- **`safedelete.queryset.SafeDeleteQueryset.all`**
  ```python
  def all(self, force_visibility=None) -> SafeDeleteQueryset: ...
  ```
  If `force_visibility` is provided, records that override on the current query, then returns Django’s cloned `.all()` queryset. This supports related-manager calls such as `.all(force_visibility=DELETED_VISIBLE)` while preserving the visibility override on the returned queryset.

- **`safedelete.queryset.SafeDeleteQueryset.filter`**
  ```python
  def filter(self, *args, **kwargs): ...
  ```
  Applies field-based visibility checks to a clone, not to the original queryset, before performing Django filtering. With `DELETED_VISIBLE_BY_FIELD`, filtering by `_safedelete_visibility_field` (default `'pk'`, or a custom value such as `'name'`) makes deleted rows visible for that filter/get operation without permanently widening the original queryset.

- **`safedelete.queryset.SafeDeleteQueryset.delete`**
  ```python
  def delete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
  ```
  Raises `AssertionError` with exact message `Cannot use 'limit' or 'offset' with delete.` when `self.query.can_filter()` is false. `force_policy == NO_DELETE` returns exactly `(0, {})`. `force_policy == HARD_DELETE` delegates to `hard_delete_policy_action()` and physically deletes only rows visible in the current queryset. Otherwise it iterates `self.all()`, calls each object’s `delete(force_policy=force_policy)`, aggregates per-model counters, clears `_result_cache`, and returns `(total_count, details_dict)`. If no objects are processed, the result is exactly `(0, {})`. Observable Django integration: `delete.alters_data = True`.

- **`hard_delete_policy_action`**
  ```python
  def hard_delete_policy_action(self) -> Tuple[int, Dict[str, int]]: ...
  ```
  Performs the queryset hard-delete branch after applying the current safedelete visibility to the query, returning Django’s normal bulk-delete `(count, details)` tuple.

- **`safedelete.queryset.SafeDeleteQueryset.undelete`**
  ```python
  def undelete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
  ```
  Raises `AssertionError` with exact message `Cannot use 'limit' or 'offset' with undelete.` when the queryset cannot be filtered. Iterates `self.all()`, calls each object’s `undelete(force_policy=force_policy)`, aggregates per-model counters, clears `_result_cache`, and returns `(total_count, details_dict)`. Use a deleted-visible queryset such as `Model.deleted_objects.all().undelete()` to restore masked rows; the default visible manager does not see them. Observable Django integration: `undelete.alters_data = True`.

### Component: Visibility outcomes for normal queryset operations

Visibility selected by `SafeDeleteManager` and carried by `SafeDeleteQueryset` must affect ordinary Django queryset evaluation automatically. Active-only, all-objects, deleted-only, and field-visible modes apply consistently to `count()`, `exists()`, `iterator()`, `aggregate()`, `first()`, `last()`, `latest()`, `earliest()`, slicing, `values_list()`, `select_related()`, set operations (`union`, `difference`, `intersection`), annotation subqueries, and `refresh_from_db()`. The manager/queryset layer provides the shared state; the query layer performs the final SQL filtering using the visibility constants `DELETED_INVISIBLE`, `DELETED_VISIBLE_BY_FIELD`/`DELETED_VISIBLE_BY_PK`, `DELETED_VISIBLE`, and `DELETED_ONLY_VISIBLE` from `safedelete.config`.

## Lazy query filtering and field-based visibility

This ability is the query-layer mechanism that makes safedelete visibility rules lazy: visibility state is carried on the Django SQL query object and the deleted-row predicate is applied only when the query is compiled or sliced. It also supports field-based visibility, where a soft-deleted row can be fetched when the query filters directly by a configured key field such as `pk`.

### Component: `safedelete.query.SafeDeleteQuery` lazy visibility state

**Import Path**: `from safedelete.query import SafeDeleteQuery`

#### Class: `safedelete.query.SafeDeleteQuery`

`SafeDeleteQuery` is the query class installed by `SafeDeleteQueryset`. Applications normally reach it through safedelete managers/querysets rather than constructing it directly, but it must remain compatible with Django’s `django.db.models.sql.Query` constructor because `SafeDeleteQueryset` creates it as `SafeDeleteQuery(self.model)` when no query is supplied.

**Signature:**
```python
class SafeDeleteQuery(django.db.models.sql.Query):
    def __init__(self, model, where=WhereNode, alias_cols: bool = True): ...
    def check_field_filter(self, **kwargs) -> None: ...
    def clone(self) -> "SafeDeleteQuery": ...
    def get_compiler(self, *args, **kwargs) -> SQLCompiler: ...
    def set_limits(self, low: Optional[int] = None, high: Optional[int] = None) -> None: ...
```

**Carried state:**
- `_safedelete_visibility`: the manager-selected visibility mode.
- `_safedelete_visibility_field`: the exact keyword field that may expose deleted rows in field-based mode; manager default is `'pk'`.
- `_safedelete_force_visibility`: an optional override set by manager/queryset helpers or field-based lookup detection.
- `_safedelete_filter_applied`: per-query-clone guard so the same deleted-field predicate is not added repeatedly.

### Component: effective visibility and lazy predicate application

`SafeDeleteQuery` uses the configured delete-marker field name from `safedelete.config.FIELD_NAME` and the visibility constants `DELETED_INVISIBLE`, `DELETED_VISIBLE_BY_FIELD`, `DELETED_ONLY_VISIBLE`, and `DELETED_VISIBLE`.

**Effective visibility precedence:** `_safedelete_force_visibility` wins when it is not `None`; otherwise `_safedelete_visibility` is used.

**Visibility outcomes:**
- `DELETED_INVISIBLE` and non-triggered `DELETED_VISIBLE_BY_FIELD` hide soft-deleted rows by requiring the configured delete field to be null.
- `DELETED_ONLY_VISIBLE` returns only soft-deleted rows by requiring the configured delete field to be non-null.
- `DELETED_VISIBLE` adds no deleted-field predicate, so active and soft-deleted rows are both visible.

The visibility predicate is applied in-place to the current query at SQL compilation time via `get_compiler(...)` and before slicing via `set_limits(low=None, high=None)`. If the query cannot be filtered, or if the predicate has already been applied to that query clone, no additional predicate is added. In `DELETED_VISIBLE` mode no predicate is added and the query is left otherwise unchanged.

### Component: field-based visibility contract

#### Method: `SafeDeleteQuery.check_field_filter`

**Signature:**
```python
def check_field_filter(self, **kwargs) -> None: ...
```

**Behavior:**
- This method only has an effect when `_safedelete_visibility == DELETED_VISIBLE_BY_FIELD`.
- It enables deleted-row visibility only when `_safedelete_visibility_field` appears as an exact top-level key in the filtering keyword arguments passed to queryset filtering. For example, with the default field `'pk'`, `filter(pk=value)` / `get(pk=value)` can expose a deleted row; `filter(name=value)` does not. With a custom visibility field such as `'name'`, the inverse applies.
- The trigger is exact keyword membership. It does not imply broad lookup parsing for positional `Q(...)` objects, related lookups, or transformed lookup names unless those names are passed as the configured field key itself.
- When triggered, the method sets the effective visibility override to `DELETED_VISIBLE` for that query clone.

This same rule is what allows `refresh_from_db()` to work for models whose default manager uses `DELETED_VISIBLE_BY_FIELD`: Django refreshes by primary-key lookup, so a deleted instance can still be reloaded when the configured visibility field is `pk`.

### Component: queryset handoff, cloning, and non-mutation guarantees

`SafeDeleteQueryset` supplies the query-layer handoff for this ability: when constructed without an explicit query it installs `SafeDeleteQuery(self.model)`, and `SafeDeleteManager.get_queryset()` copies the manager’s `_safedelete_visibility` and `_safedelete_visibility_field` onto the query.

`SafeDeleteQuery.clone()` must preserve the safedelete visibility state listed above so ordinary Django queryset operations keep the same visibility rules after cloning. Field-based visibility detection must be applied to a cloned queryset, not to the original queryset object. As a result, calling `get(pk=...)` or chaining `filter(pk=...)` in `DELETED_VISIBLE_BY_FIELD` mode may widen that clone to include a deleted row, but it must not permanently widen the original queryset or sibling querysets; later operations such as `count()` on the original still use the original visibility.

### Component: observable query behavior

Because filtering is attached at the query-compilation/slicing layer, safedelete visibility applies consistently to normal evaluation paths: iteration, `count()`/`exists()`, aggregates, `first()`/`last()`/`latest()`/`earliest()`, `values_list()`, slicing, `select_related()`, set operations such as `union()`, `difference()`, and `intersection()`, and annotation/subquery expressions.

A `SafeDeleteQueryset` used as another query’s right-hand side, including `field__in=<safedelete queryset>` and `id__in=<values_list queryset>`, must still apply its own lazy visibility before contributing rows to the outer query. Therefore deleted rows remain excluded from such subqueries unless that inner queryset’s visibility mode or force-visibility override makes them visible.

## Revival-aware create and uniqueness handling

This ability keeps soft-deleted database rows compatible with Django create/update and validation workflows: `update_or_create()` can revive an eligible deleted row before applying updates, while uniqueness validation treats deleted rows as still-present records.

### Component: Revival-aware manager writes

**Import Path**: `from safedelete.managers import SafeDeleteManager`

#### Method: `SafeDeleteManager.update_or_create`

**Signature:**
```python
def update_or_create(self, defaults=None, **kwargs) -> Tuple[models.Model, bool]: ...
```

**Parameters:**
- `defaults`: optional dictionary of field values for Django's normal update/create operation. Both omitted `defaults` and an empty dict such as `{}` are valid and must still follow the normal Django `update_or_create()` path.
- `**kwargs`: lookup fields used to identify the row.

**Returns:**
- `(obj, created)`, matching Django's manager contract.

**Notes (Logic & Behavior):**
- Revival lookup is attempted only when a single logical match is meaningful because either:
  - `self.model.has_unique_fields()` is `True`, or
  - `'pk'` is present in `kwargs`, or
  - the concrete primary-key field name (`self.model._meta.pk.name`) is present in `kwargs`.
- Primary-key based revival applies even when the model has no other unique fields. This includes custom primary-key field names such as `custom_id`.
- The manager searches among matching deleted rows as well as visible rows. If it finds a matching deleted instance whose `_safedelete_policy` is `SOFT_DELETE` or `SOFT_DELETE_CASCADE`, it revives that instance before continuing.
- Matching rows whose policy is not one of the soft-delete policies are not specially revived; the method falls through to standard Django `update_or_create()` behavior.
- Revival must use the configured delete-marker field name (`FIELD_NAME`, setting-backed and defaulting to `'deleted'`) and normal model save semantics: the deleted marker is cleared and the instance is saved, so the same undelete-on-save side effects documented for `SafeDeleteModel.save()` apply.
- Revival is only a pre-step. After any eligible row is revived, the method still delegates to Django's ordinary `update_or_create(defaults=defaults, **kwargs)`, so `defaults` are applied to the revived row exactly as they would be applied to an already-active existing row.
- When an object is revived, the returned `created` flag is normally `False`. If Django setting `SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED = True`, the same revival is reported with `created == True`; this setting changes only the returned boolean, not whether or how the row is revived.

#### Supporting policy helper on `SafeDeleteManager`

**Signature:**
```python
@staticmethod
def get_soft_delete_policies(): ...
```

This helper represents the revivable policy set for manager writes. Its effective contract for this ability is that only `SOFT_DELETE` and `SOFT_DELETE_CASCADE` count as soft-delete policies eligible for `update_or_create()` revival.

### Component: Detecting uniqueness-sensitive models

**Import Path**: `from safedelete.models import SafeDeleteModel`

#### Class method: `SafeDeleteModel.has_unique_fields`

**Signature:**
```python
@classmethod
def has_unique_fields(cls) -> bool: ...
```

**Returns:**
- `True` when the model has at least one uniqueness rule relevant to revival-aware lookup.
- `False` when it has no such uniqueness rule.

**Relevant uniqueness rules:**
- Any concrete field with `unique=True`.
- `Meta.unique_together`.
- Unconditional `UniqueConstraint` entries. On Django versions exposing `_meta.total_unique_constraints`, this value is used and therefore conditional unique constraints are not counted. On older supported Django versions, constraints count only when they are `UniqueConstraint` instances with `condition is None`.

This method is used by `SafeDeleteManager.update_or_create()` to decide whether a non-primary-key lookup should search for a deleted row before running Django's normal create/update behavior.

### Component: Uniqueness validation against deleted rows

**Import Path**: `from safedelete.models import SafeDeleteModel`

#### User-facing validation behavior

`SafeDeleteModel` subclasses must make Django's normal `validate_unique()` include soft-deleted rows that still exist in the database. A new instance that duplicates a unique value held by a soft-deleted row raises `django.core.exceptions.ValidationError`, even though that conflicting row is hidden from the default manager.

The error structure follows Django's standard uniqueness validation shape:
- single-field uniqueness conflicts are attached to that field name;
- multi-field uniqueness conflicts, including `unique_together` and multi-field `UniqueConstraint`, are attached under `django.db.models.base.NON_FIELD_ERRORS`.

#### Internal Django override: `SafeDeleteModel._perform_unique_checks`

**Signature:**
```python
def _perform_unique_checks(self, unique_checks) -> Dict[str, List[ValidationError]]: ...
```

This is the compatibility hook that makes `validate_unique()` safedelete-aware. For each complete uniqueness lookup, it checks through `all_objects` when the target model provides that manager, so deleted rows participate in conflict detection; otherwise it falls back to the model's default manager. Existing instances exclude their own primary key from the conflict query, preserving Django's normal edit behavior.

### Component: Configuration dependencies

The revival and uniqueness behavior must consistently honor the configured safedelete field names and settings:
- The delete marker is addressed through `FIELD_NAME`, derived from `SAFE_DELETE_FIELD_NAME` and defaulting to `'deleted'`. Revival logic must not hard-code the field name.
- `SOFT_DELETE` and `SOFT_DELETE_CASCADE` are the only policies treated as revivable by manager-level `update_or_create()`.
- `SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED` affects only the `created` value returned from `SafeDeleteManager.update_or_create()` after a revival; it does not alter uniqueness validation or the saved database state.

## Relationship traversal and cascade safety

This ability governs how `django-safedelete` plans deletions across Django relationships: it determines whether a hard delete would cascade, propagates `SOFT_DELETE_CASCADE` only to safedelete-enabled related models, preserves protected relationships, and applies Django-style `on_delete` field updates without physically deleting retained rows.

### Component: Cascade-aware policy methods on `SafeDeleteModel`

**Import Path**: `from safedelete.models import SafeDeleteModel`

#### Method: `SafeDeleteModel.hard_delete_cascade_policy_action`

**Signature:**
```python
def hard_delete_cascade_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

**Behavior:**
This method implements the `HARD_DELETE_NOCASCADE` policy. It physically deletes `self` only when deleting the object would not delete any related object through Django’s deletion graph. If deletion would cascade to another object, it falls back to soft-deleting only `self` with the normal `SOFT_DELETE` policy.

**Relationship rules:**
- `on_delete=CASCADE` relations make hard deletion unsafe and cause the fallback soft delete.
- `on_delete=SET_NULL`, `SET_DEFAULT`, and `SET(...)` relations do not by themselves make hard deletion unsafe; the object may be hard-deleted and related fields are updated by Django.
- `on_delete=PROTECT` relations still raise `django.db.models.deletion.ProtectedError` when the hard-delete path is attempted.
- The safety check must follow Django deletion-collector semantics broadly enough to include ordinary reverse foreign keys, generic relations, and self-referential cascades.

**Returns:**
A Django/safedelete delete tuple `(count, details)`. The fallback soft-delete case returns the soft-delete count for the root object only; a safe hard delete returns Django’s hard-delete result.

#### Method: `SafeDeleteModel.soft_delete_cascade_policy_action`

**Signature:**
```python
def soft_delete_cascade_policy_action(self, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

**Behavior:**
This method implements `SOFT_DELETE_CASCADE`. It walks the same related-object graph Django would consider for deletion, soft-deletes eligible safedelete related objects, then soft-deletes `self`.

**Protected relations:**
- Before masking anything, protected related objects are inspected.
- A `ProtectedError` is raised only for protected objects that are not already soft-deleted. Safedelete-enabled protected objects whose configured delete marker (`FIELD_NAME`) is already set are ignored for this blocking check.
- The raised exception type is `django.db.models.deletion.ProtectedError`; its protected-object payload contains the still-active protected objects.

**Which related objects are masked:**
- Only safedelete-enabled related model instances participate in recursive masking.
- Plain Django model instances encountered in the delete graph are never soft-deleted by safedelete cascade.
- Already soft-deleted safedelete related objects are skipped rather than deleted again.
- Cascaded child soft deletes are invoked with cascade context, so the configured cascade marker field (`DELETED_BY_CASCADE_FIELD_NAME`, default `deleted_by_cascade`) is set to `True` on children that support that field.
- Safedelete models that set the cascade marker attribute to `None` can still be soft-deleted during cascade delete, but they cannot record that the delete came from a cascade.

**Field-update behavior:**
Plain or safedelete related rows governed by `SET_NULL`, `SET_DEFAULT`, or `SET(...)` are preserved and have their foreign-key fields updated according to Django’s `on_delete` rule. These field updates occur after the root object’s soft-delete lifecycle has run, so soft-delete signal observers for the root still see the pre-update relationship state.

**Returns:**
`(total_count, details_dict)`, aggregating the root object plus each safedelete-enabled related object actually soft-deleted. `details_dict` is keyed by Django model labels such as `'app_label.ModelName'`. Non-safedelete rows that are merely preserved or updated through `SET_*` behavior do not add count entries.

### Component: Cascade undelete boundaries

#### Method: `SafeDeleteModel.undelete` cascade branch

**Signature:**
```python
def undelete(self, force_policy: Optional[int] = None, **kwargs) -> Tuple[int, Dict[str, int]]: ...
```

When the effective undelete policy is `SOFT_DELETE_CASCADE`, `SafeDeleteModel.undelete()` restores `self` and then restores only related safedelete objects that are both currently soft-deleted and marked with `DELETED_BY_CASCADE_FIELD_NAME=True`.

The cascade marker is also a traversal boundary: during cascade undelete, traversal continues through the root and through nodes marked as deleted by cascade, but it does not continue through independently deleted or unmarked related nodes. This prevents descendants of an independently deleted branch from being restored accidentally.

Recursive child undelete calls use each child’s own undelete policy unless explicitly invoked separately; the parent’s `force_policy` is not propagated to related children. The returned `(count, details)` aggregates only safedelete objects actually restored. A safedelete model that opted out of the cascade marker field may have been soft-deleted during cascade delete, but it is not automatically restored by cascade undelete and must be undeleted explicitly if desired.

### Component: Supporting relationship helpers

The internal relationship traversal helper, `related_objects`, provides the object stream used by cascade delete, cascade undelete, admin related-object previews, and hard-delete safety checks. Its observable contract is to follow Django’s deletion graph for the object’s write database and exclude the root object from the yielded related objects, while supporting marker-pruned traversal for cascade undelete.

The internal hard-delete safety helper, `can_hard_delete`, answers whether the traversal would yield any related object. `HARD_DELETE_NOCASCADE` relies on that answer: no related objects means hard deletion is allowed; any cascade-deleted related object means the policy must mask the root instead of physically deleting it.

## Admin integration for deleted records

`django-safedelete` integrates with Django admin by making soft-deleted rows visible to admin changelists, providing deletion-state filtering, rendering deleted rows with a CSS marker, and adding confirmation-based admin actions for undeleting or permanently hard-deleting selected soft-deleted records.

### Component: Row rendering helpers

#### Function: `safedelete.admin.highlight_deleted`

**Import Path**: `from safedelete.admin import highlight_deleted`

**Signature:**
```python
def highlight_deleted(obj): ...
```

**Behavior:**
- Uses the configurable safedelete marker field `FIELD_NAME` to decide whether `obj` is deleted.
- Converts `obj` with its text/string representation and escapes it for safe admin HTML output.
- If the object is not deleted, returns the escaped string directly.
- If the object is deleted, returns HTML exactly in the form `<span class="deleted">…</span>` around the escaped object string.
- `highlight_deleted.short_description` is `_("Name")`.

#### Method: `SafeDeleteAdmin.highlight_deleted_field`

**Signature:**
```python
def highlight_deleted_field(self, obj): ...
```

**Behavior:**
- Intended for use in `list_display` when an admin wants to highlight and sort by a specific field rather than by `obj.__str__()`.
- Reads the field named by `self.field_to_highlight`, escapes its value, and returns either the escaped value for active objects or `<span class="deleted">…</span>` for deleted objects.
- If `field_to_highlight` is misconfigured such that field lookup raises `TypeError`, raises `ValueError("Must set field_to_highlight to your field's name (as a string)")`.
- `highlight_deleted_field.short_description` defaults to `_("Override this name (see docs)")` and may be overwritten by subclasses.
- `highlight_deleted_field.admin_order_field = "_highlighted_field"`.

### Component: Admin changelist queryset and defaults

#### Class: `safedelete.admin.SafeDeleteAdmin`

**Import Path**: `from safedelete.admin import SafeDeleteAdmin`

**Signature:**
```python
class SafeDeleteAdmin(admin.ModelAdmin): ...
```

Construct it like a normal Django `ModelAdmin`, for example `SafeDeleteAdmin(model, admin_site)` or through Django admin registration.

**Class defaults:**
- `undelete_selected_confirmation_template = "safedelete/undelete_selected_confirmation.html"`
- `hard_delete_selected_confirmation_template = "safedelete/hard_delete_selected_confirmation.html"`
- `list_display = (FIELD_NAME,)`
- `list_filter = (FIELD_NAME,)`
- `actions = ('undelete_selected', 'hard_delete_soft_deleted')`
- `field_to_highlight = None`
- admin media includes CSS path `safedelete/admin.css` for all media.

`SafeDeleteAdmin.list_filter` does **not** include `SafeDeleteAdminFilter` by default; callers that want the custom sidebar choices append/register `SafeDeleteAdminFilter` explicitly.

#### Method: `safedelete.admin.SafeDeleteAdmin.get_queryset`

**Signature:**
```python
def get_queryset(self, request): ...
```

**Returns:** a Django queryset for the admin changelist.

**Behavior:**
- Obtains `self.model.all_objects.all()` so deleted rows are present before admin filtering. If obtaining that queryset fails for any reason, falls back to `self.model._default_manager.all()`.
- If `self.field_to_highlight` is truthy, annotates the queryset with `_highlighted_field` using that field name so `highlight_deleted_field` can be sortable.
- Reads ordering from `self.get_ordering(request)` and applies `queryset.order_by(*ordering)` only when a non-empty ordering is returned.

#### Compatibility alias: `safedelete.admin.SafeDeleteAdmin.queryset`

**Signature:**
```python
def queryset(self, request): ...
```

Delegates to `get_queryset(request)` for older Django compatibility.

#### Method: `log_undeletion`

**Signature:**
```python
def log_undeletion(self, request, obj, object_repr): ...
```

Overridable hook called once per object immediately before confirmed bulk undelete. The default implementation writes a Django admin `LogEntry` for the admin user, target object, object representation, and `CHANGE` action flag.

### Component: Deleted-state changelist filter

#### Class: `safedelete.admin.SafeDeleteAdminFilter`

**Import Path**: `from safedelete.admin import SafeDeleteAdminFilter` (the supported public path is `safedelete.admin`; there is no separate public bare `admin` module import contract.)

**Signature:**
```python
class SafeDeleteAdminFilter(admin.SimpleListFilter): ...
```

**Class attributes:**
- `title = _("Deleted")`
- `parameter_name = FIELD_NAME`

#### Method: `lookups`

**Signature:**
```python
def lookups(self, request, model_admin): ...
```

**Returns:**
```python
(
    (self.parameter_name, _("All (Including Deleted)")),
    (self.parameter_name + "_only", _("Deleted Only")),
)
```

#### Method: `safedelete.admin.SafeDeleteAdminFilter.queryset`

**Signature:**
```python
def queryset(self, request, queryset): ...
```

**Behavior:**
- If `self.value() == self.parameter_name`, returns the incoming queryset unchanged, showing active and deleted rows together.
- If `self.value() == self.parameter_name + "_only"`, returns `queryset.filter(**{self.parameter_name + '__isnull': False})`, showing deleted rows only.
- For any other value, including the unselected/default state, returns `queryset.filter(**{self.parameter_name + '__isnull': True})`, showing active rows only.

### Component: Bulk admin actions for soft-deleted records

`SafeDeleteAdmin` registers two admin actions. Both require `has_delete_permission(request)` and raise `django.core.exceptions.PermissionDenied` when permission is missing. Both first narrow the incoming selection to rows where `{FIELD_NAME + '__isnull': False}`, so active rows in a mixed selection are ignored.

#### Method: `undelete_selected`

**Signature:**
```python
def undelete_selected(self, request, queryset): ...
```

**Admin metadata:**
- `undelete_selected.short_description = _("Undelete selected %(verbose_name_plural)s")`

**Behavior:**
- Asserts that the queryset has an `undelete` method; this action is meant for safedelete querysets.
- Initial action submission without a truthy `request.POST.get('post')` returns a `TemplateResponse` using `undelete_selected_confirmation_template`.
- The confirmation context contains `title` set to `_("Are you sure?")`, plus `objects_name`, `queryset`, `opts`, `app_label`, `action_checkbox_name`, and `related_list`. `related_list` contains the related objects listed for each selected soft-deleted object.
- Confirmed submission with a truthy `post` value logs each selected object through `log_undeletion(...)`, calls `queryset.undelete()[0]`, sends a message, and returns `None` so Django displays the changelist again.
- If fewer objects are changed than requested, the warning message is exactly `Successfully undeleted %(count_changed)d of the %(count_requested)d selected %(items)s.` with `messages.WARNING`.
- If all requested objects are changed, the success message is exactly `Successfully undeleted %(count)d %(items)s.` with `messages.SUCCESS`.

#### Method: `hard_delete_soft_deleted`

**Signature:**
```python
def hard_delete_soft_deleted(self, request, queryset): ...
```

**Admin metadata:**
- `hard_delete_soft_deleted.short_description = _("Hard delete selected soft deleted %(verbose_name_plural)s")`

**Behavior:**
- Initial action submission without a truthy `request.POST.get('post')` returns a `TemplateResponse` using `hard_delete_selected_confirmation_template`.
- The confirmation context contains `title` set to `_("Are you sure?")`, plus `objects_name`, the narrowed soft-deleted `queryset`, `opts`, `app_label`, `action_checkbox_name`, and `related_list`.
- Confirmed submission with a truthy `post` value permanently removes selected soft-deleted rows by calling the safedelete queryset delete path with `force_policy=HARD_DELETE`, uses the returned changed count, sends a message, and returns `None` so Django displays the changelist again.
- If fewer objects are changed than requested, the warning message is exactly `Successfully hard deleted %(count_changed)d of the %(count_requested)d selected %(items)s.` with `messages.WARNING`.
- If all requested objects are changed, the success message is exactly `Successfully hard deleted %(count)d %(items)s.` with `messages.SUCCESS`.

**Template contract:** the shipped confirmation templates post the selected primary keys under Django’s action checkbox name, include hidden `action` values of `undelete_selected` or `hard_delete_soft_deleted`, and include hidden `post` value `yes` for confirmation.

### Component: Shared safedelete dependencies

All admin integration points use the same configurable `FIELD_NAME`: row highlighting, `SafeDeleteAdminFilter.parameter_name`, default `SafeDeleteAdmin.list_display`, default `SafeDeleteAdmin.list_filter`, and action narrowing. The bulk actions rely on safedelete queryset lifecycle methods: `undelete()` for restoration and `delete(force_policy=HARD_DELETE)` for permanent deletion.

## Configuration constants and signals

This ability defines the configuration surface shared by the rest of `django-safedelete`: policy constants, visibility constants, settings-derived field names, the optional revival-return setting, and Django signals for soft-delete and undelete lifecycle hooks.

### Component: Public constants and supported import paths

`safedelete.config` is the canonical definition module for the integer constants. The main public constants are also re-exported from the package root, and the delete-policy constants are available from `safedelete.models` because public model examples import them there.

**Import Paths:**
- Canonical: `from safedelete.config import HARD_DELETE, SOFT_DELETE, SOFT_DELETE_CASCADE, HARD_DELETE_NOCASCADE, NO_DELETE`
- Package root: `from safedelete import HARD_DELETE, SOFT_DELETE, SOFT_DELETE_CASCADE, HARD_DELETE_NOCASCADE, NO_DELETE`
- Model-module compatibility: `from safedelete.models import HARD_DELETE, SOFT_DELETE, SOFT_DELETE_CASCADE, HARD_DELETE_NOCASCADE, NO_DELETE`

**Delete policy values:**
```python
HARD_DELETE = 0
SOFT_DELETE = 1
SOFT_DELETE_CASCADE = 2
HARD_DELETE_NOCASCADE = 3
NO_DELETE = 4
```

These values are used by `_safedelete_policy` on `SafeDeleteModel` subclasses and by `delete(force_policy=...)` / `undelete(force_policy=...)` call paths.

**Import Paths for visibility constants:**
- Canonical: `from safedelete.config import DELETED_INVISIBLE, DELETED_VISIBLE_BY_PK, DELETED_VISIBLE_BY_FIELD, DELETED_ONLY_VISIBLE, DELETED_VISIBLE`
- Package root exports: `from safedelete import DELETED_INVISIBLE, DELETED_VISIBLE_BY_PK, DELETED_VISIBLE_BY_FIELD`

**Visibility values:**
```python
DELETED_INVISIBLE = 10
DELETED_VISIBLE_BY_FIELD = DELETED_VISIBLE_BY_PK = 11
DELETED_ONLY_VISIBLE = 12
DELETED_VISIBLE = 13
```

`DELETED_VISIBLE_BY_PK` is an alias of `DELETED_VISIBLE_BY_FIELD`; both names must resolve to the same integer value. `DELETED_INVISIBLE` hides masked rows by default. `DELETED_VISIBLE_BY_FIELD` hides masked rows except when filtering by the manager’s configured visibility field, which defaults to `'pk'`. `DELETED_VISIBLE` exposes active and deleted rows, and `DELETED_ONLY_VISIBLE` exposes only rows with a non-null delete marker.

`safedelete.__all__` should include the package-root exports: `HARD_DELETE`, `SOFT_DELETE`, `SOFT_DELETE_CASCADE`, `HARD_DELETE_NOCASCADE`, `NO_DELETE`, `DELETED_INVISIBLE`, `DELETED_VISIBLE_BY_PK`, and `DELETED_VISIBLE_BY_FIELD`.

### Component: Settings-backed field-name constants

**Import Path:** `from safedelete.config import FIELD_NAME, DELETED_BY_CASCADE_FIELD_NAME`

`FIELD_NAME` and `DELETED_BY_CASCADE_FIELD_NAME` are module constants computed when `safedelete.config` is imported:

```python
FIELD_NAME = getattr(settings, 'SAFE_DELETE_FIELD_NAME', 'deleted')
DELETED_BY_CASCADE_FIELD_NAME = getattr(settings, 'SAFE_DELETE_CASCADED_FIELD_NAME', 'deleted_by_cascade')
```

`SAFE_DELETE_FIELD_NAME` controls the actual model attribute/field name used for the soft-delete timestamp marker. If absent, the field name is `'deleted'`. `SAFE_DELETE_CASCADED_FIELD_NAME` controls the model attribute/field name used to record cascade-origin deletion. If absent, the field name is `'deleted_by_cascade'`.

Implementations must use these constants consistently anywhere the library creates, reads, writes, filters, or annotates these fields. They affect model field creation, `SafeDeleteModel.save()`, soft-delete and undelete state transitions, cascade restoration checks, admin filtering/highlighting, uniqueness/revival logic, and lazy query visibility predicates. Because they are import-time module constants, changing the Django setting after import does not automatically recompute them unless the module is reloaded.

### Component: Revival-behavior setting

**Setting:** `SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED`

This optional Django setting is read as `getattr(settings, 'SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED', False)`, so its default when absent is `False`.

When `SafeDeleteManager.update_or_create()` revives a matching soft-deleted row, the returned `(obj, created)` tuple normally reports `created == False`, because the database row already existed. If `SAFE_DELETE_INTERPRET_UNDELETED_OBJECTS_AS_CREATED = True`, a revived row is instead reported with `created == True`. This setting affects only the returned boolean; it does not change which row is revived or how the delete marker is cleared.

### Component: Soft-delete lifecycle signals

**Import Path:** `from safedelete.signals import pre_softdelete, post_softdelete, post_undelete`

**Signal definitions:**
```python
pre_softdelete = ModelSignal(use_caching=True)
post_softdelete = ModelSignal(use_caching=True)
post_undelete = ModelSignal(use_caching=True)
```

These are Django `ModelSignal` objects and support the standard `.connect()` / `.disconnect()` API, including passing a model class as `sender`.

**Public payload contract:** each custom signal is sent with:
- `sender=self.__class__`
- `instance=self`
- `using=<database alias>`

No additional payload keys are part of the documented contract. The database alias is the explicit `using` keyword argument when one is supplied to the save/delete path; otherwise it is the write database resolved for the model instance.

**Soft-delete emission order:** for a soft-delete operation, the object first receives a timestamp in `FIELD_NAME`. If the operation is a cascade delete, `DELETED_BY_CASCADE_FIELD_NAME` is also set to `True`. The `using` database is then resolved, `pre_softdelete` is sent before persistence, the object is saved with `keep_deleted=True`, and `post_softdelete` is sent after that save completes.

**Undelete emission order and condition:** `post_undelete` is emitted from `SafeDeleteModel.save()` only when all of the following are true: `keep_deleted` is false, the instance had a truthy delete marker before the save, and `self.pk` was already set. The save clears `FIELD_NAME`, resets `DELETED_BY_CASCADE_FIELD_NAME` to `False`, persists the object, and then sends `post_undelete`. Ordinary saves of active objects and first saves of new objects must not emit `post_undelete`.

These constants and signals are consumed by model save/delete behavior, manager revival logic, queryset visibility rules, relationship cascade handling, and admin integration; keeping their values and emission contracts stable is required for compatible integrations.

## Custom manager and queryset extension points

`django-safedelete` supports project-specific managers and querysets while preserving safedelete visibility, lazy filtering, and lifecycle-aware bulk delete/undelete behavior. The supported extension points are custom `SafeDeleteQueryset` subclasses, `SafeDeleteManager` subclasses bound to those querysets, direct `SafeDeleteManager(CustomQuerySet)` construction, and queryset `as_manager()`.

### Component: Manager extension contract

**Import Path:** `from safedelete.managers import SafeDeleteManager, SafeDeleteAllManager, SafeDeleteDeletedManager`

#### Class: `safedelete.managers.SafeDeleteManager`

**Signature:**
```python
class SafeDeleteManager(models.Manager):
    _safedelete_visibility: int = DELETED_INVISIBLE
    _safedelete_visibility_field: str = 'pk'
    _queryset_class = SafeDeleteQueryset

    def __init__(self, queryset_class: Optional[Type[SafeDeleteQueryset]] = None): ...
    def get_queryset(self): ...
    def all(self, **kwargs) -> models.QuerySet: ...
    def all_with_deleted(self) -> models.QuerySet: ...
    def deleted_only(self) -> models.QuerySet: ...
```

**Behavior and extension points:**
- `queryset_class` may be supplied either by keyword or positionally, including the supported form `SafeDeleteManager(CustomQuerySet)`. When provided, it becomes the manager’s queryset class for all query-producing methods.
- A manager subclass may instead set `_queryset_class = CustomQuerySet` at class level.
- `CustomQuerySet` should inherit from `SafeDeleteQueryset`; that inheritance is the compatibility contract that keeps safedelete lazy visibility, `delete()`, `undelete()`, and queryset chaining available.
- `get_queryset()` returns an instance of the configured queryset class for `self.model` and `self._db`, with the manager’s safedelete visibility settings transferred to the queryset/query layer.
- `all(**kwargs)` accepts `force_visibility`. It starts from `get_queryset()` and returns that queryset with the optional forced visibility applied; it must not discard the configured queryset subclass.
- `all_with_deleted()` is equivalent to requesting `DELETED_VISIBLE` visibility through `all(...)`.
- `deleted_only()` is equivalent to requesting `DELETED_ONLY_VISIBLE` visibility through `all(...)`.
- `all_with_deleted()` and `deleted_only()` return the configured queryset subclass, so custom queryset methods remain chainable after visibility helpers, for example `Model.objects.deleted_only().green()`.

Manager-only convenience methods are supported by defining them on a `SafeDeleteManager` subclass. Such methods should obtain the custom queryset through `get_queryset()` when they need queryset-defined methods. Queryset methods are not automatically manager methods unless the manager class provides them or is generated from the queryset through `as_manager()`.

#### Class: `safedelete.managers.SafeDeleteAllManager`

**Signature:**
```python
class SafeDeleteAllManager(SafeDeleteManager): ...
```

A `SafeDeleteManager` subclass whose visibility mode exposes both active and soft-deleted rows. It is the built-in class used for `SafeDeleteModel.all_objects`.

#### Class: `safedelete.managers.SafeDeleteDeletedManager`

**Signature:**
```python
class SafeDeleteDeletedManager(SafeDeleteManager): ...
```

A `SafeDeleteManager` subclass whose visibility mode exposes only soft-deleted rows. It is the built-in class used for `SafeDeleteModel.deleted_objects`.

### Component: Queryset extension contract

**Import Paths:**
- Canonical: `from safedelete.queryset import SafeDeleteQueryset`
- Supported re-export: `from safedelete.managers import SafeDeleteQueryset`

Both import forms refer to the same class; the `safedelete.managers` module exposes `SafeDeleteQueryset` at module scope for compatibility with manager customization code.

#### Class: `safedelete.queryset.SafeDeleteQueryset`

**Signature:**
```python
class SafeDeleteQueryset(query.QuerySet):
    def __init__(
        self,
        model: Optional[Type[models.Model]] = None,
        query: Optional[SafeDeleteQuery] = None,
        using: Optional[str] = None,
        hints: Optional[Dict[str, models.Model]] = None,
    ): ...

    @classmethod
    def as_manager(cls): ...

    def all(self, force_visibility=None): ...
    def filter(self, *args, **kwargs): ...
    def delete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
    def undelete(self, force_policy: Optional[int] = None) -> Tuple[int, Dict[str, int]]: ...
```

**Behavior and extension points:**
- When no query is supplied, the queryset uses the safedelete-aware query object so deleted-row filtering remains lazy and visibility-aware.
- Subclasses may add chainable filters or helpers by returning normal queryset operations such as `self.filter(...)`.
- `all(force_visibility=None)` returns Django’s cloned queryset result while carrying any requested forced visibility into that result. This is the queryset-level counterpart to manager visibility helpers.
- `filter(*args, **kwargs)` preserves field-based visibility behavior before applying normal Django filtering, so custom queryset methods that call `filter()` still participate in safedelete’s “visible by configured field” mode.
- `delete(force_policy=None)` and `undelete(force_policy=None)` keep the bulk lifecycle contracts documented in the visibility/queryset section: they return `(total_count, per_model_dict)`, clear cached results after execution, and use the fixed assertion messages `"Cannot use 'limit' or 'offset' with delete."` and `"Cannot use 'limit' or 'offset' with undelete."` when called on a queryset that cannot be filtered.

#### `SafeDeleteQueryset.as_manager()`

**Signature:**
```python
@classmethod
def as_manager(cls): ...
```

**Returns:**
An instantiated `SafeDeleteManager`-derived manager object for the queryset class, not a manager class or factory.

**Behavior:**
- The returned object is an instance of `SafeDeleteManager` and uses the queryset subclass as its queryset source.
- The returned manager must not itself expose an `as_manager` attribute.
- The queryset class’s `as_manager` descriptor is marked with `queryset_only = True`, matching Django’s queryset-to-manager compatibility convention.

### Component: Supported customization patterns

1. Define `class CustomQuerySet(SafeDeleteQueryset)` and add queryset methods such as `green(self)` that return filtered querysets.
2. Define `class CustomManager(SafeDeleteManager)` with `_queryset_class = CustomQuerySet`; optional manager-only methods can delegate to `self.get_queryset()`.
3. Assign `objects = SafeDeleteManager(CustomQuerySet)` directly on a model when no custom manager methods are needed.
4. Assign `objects = CustomQuerySet.as_manager()` when queryset methods should be copied into an instantiated safedelete manager.

All supported patterns must preserve the configured queryset subclass through `get_queryset()`, `all_with_deleted()`, and `deleted_only()`, so custom queryset behavior composes with safedelete visibility and bulk lifecycle operations.

# `set()` method in omdict1D swaps key and value parameters

## Bug description

When using the `set()` method in omdict1D, it appears that the key and value parameters are swapped, causing errors when trying to use the method.

## Reproduction

```python
from furl import omdict1D

# Create a new omdict1D instance
omd = omdict1D()

# This should work but fails
omd.set("key", "value")
```

## Error output

```
TypeError: unhashable type: 'list'
```

The error occurs because internally the method is trying to use the value as a key, which fails when the value is an unhashable type like a list.

## Expected behavior

The `set()` method should accept a key and a value in that order, and correctly store the value under the given key, just like the `__setitem__` method does.

## Actual behavior

The method swaps the parameters, attempting to use the value as the key and the key as the value, which causes errors when the value is not hashable.

## Environment

- furl version: latest
- Python 3.10

## Additional notes

This issue only affects the `set()` method. The `__setitem__` method (used when doing `omd[key] = value`) works correctly.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

callable_attr function returns True for non-existent attributes

#### Description

The `callable_attr` function in `furl/common.py` incorrectly returns `True` when checking for non-existent attributes on objects. This causes various methods throughout the codebase to fail when they attempt to call these non-existent attributes.

#### Steps/Code to Reproduce

```python
from furl.common import callable_attr

class TestObj:
    def existing_method(self):
        pass

obj = TestObj()

# This should return False but returns True
print(callable_attr(obj, 'non_existent_method'))  # Expected: False, Actual: True
print(callable_attr(obj, 'existing_method'))      # Expected: True, Actual: True
```

The issue manifests when using furl objects:

```python
import furl

f = furl.furl('http://example.com/path?key=value')
# Various operations fail with AttributeError: 'NoneType' object has no attribute...
# or AttributeError: 'int' object has no attribute...
```

This affects multiple components including Path, Query, Fragment, and the main furl class, causing widespread test failures with AttributeError exceptions when the code tries to call methods that don't actually exist on the objects.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

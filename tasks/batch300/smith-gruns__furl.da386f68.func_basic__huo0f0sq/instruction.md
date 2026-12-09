omdict1D._set() method returns None instead of self, breaking method chaining

When using the `_set()` method on `omdict1D` objects, the method now returns `None` instead of returning `self`, which breaks method chaining functionality that was previously working.

#### Steps/Code to Reproduce

```python
from furl.omdict1D import omdict1D

# This used to work but now fails
omd = omdict1D()
result = omd._set('key', 'value')
print(result)  # Expected: omdict1D object, Actual: None

# Method chaining is now broken
omd = omdict1D()
try:
    chained = omd._set('key1', 'value1')._set('key2', 'value2')
except AttributeError as e:
    print(f"Error: {e}")  # 'NoneType' object has no attribute '_set'
```

Additionally, the behavior for handling iterable values has changed unexpectedly - iterable values are now being wrapped in a tuple instead of being used directly.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

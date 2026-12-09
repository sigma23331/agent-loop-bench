`is_iterable_but_not_string` function returns incorrect results for strings

#### Description

The `is_iterable_but_not_string` function in `furl/common.py` is returning incorrect boolean values. It appears to be treating strings as non-iterable when they should be considered iterable but excluded by the function's logic.

#### Steps/Code to Reproduce

```python
from furl.common import is_iterable_but_not_string

# Test with a string - should return False
result = is_iterable_but_not_string("hello")
print(f"String 'hello': {result}")  # Expected: False, but getting True

# Test with a list - should return True  
result = is_iterable_but_not_string([1, 2, 3])
print(f"List [1, 2, 3]: {result}")  # Expected: True, but getting True

# Test with a non-iterable - should return False
result = is_iterable_but_not_string(42)
print(f"Integer 42: {result}")  # Expected: False, but getting True
```

The function seems to be returning `True` for all inputs when it should distinguish between iterables that are strings (return `False`) and iterables that are not strings (return `True`), while also returning `False` for non-iterables.

This affects URL path and query parameter handling throughout the furl library, causing various parsing and manipulation operations to behave incorrectly.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

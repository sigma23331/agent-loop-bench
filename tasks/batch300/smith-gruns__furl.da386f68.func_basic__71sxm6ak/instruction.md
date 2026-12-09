furl equality comparison broken - __ne__ returns wrong result

When comparing furl objects for inequality, the `!=` operator returns the opposite of what it should. Two identical furl objects are being reported as not equal when they should be equal.

#### Steps/Code to Reproduce

```python
from furl import furl

# Create two identical furl objects
f1 = furl('https://example.com/path?param=value')
f2 = furl('https://example.com/path?param=value')

# These should be equal
print(f"f1 == f2: {f1 == f2}")  # Expected: True
print(f"f1 != f2: {f1 != f2}")  # Expected: False, but returns True

# Same issue with empty furl objects
f3 = furl()
f4 = furl()
print(f"f3 == f4: {f3 == f4}")  # Expected: True  
print(f"f3 != f4: {f3 != f4}")  # Expected: False, but returns True
```

The `==` operator works correctly, but the `!=` operator gives the wrong result. Two identical furl objects should not be considered unequal.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

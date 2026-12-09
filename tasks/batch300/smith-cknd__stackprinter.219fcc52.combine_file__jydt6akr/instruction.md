#### Description

The `trim_source` function in `utils.py` is returning a string instead of the expected `OrderedDict` structure, causing multiple formatting functions to fail.

#### Steps/Code to Reproduce

```python
import stackprinter

def test_function():
    msg = stackprinter.format()
    print(msg)

test_function()
```

This will raise an `AttributeError` when the code tries to access dictionary methods on what is now a string return value from `trim_source`.

The issue also affects exception formatting:

```python
import stackprinter

class TestClass:
    @property 
    def some_property(self):
        raise Exception("test error")

try:
    TestClass().some_property
except:
    msg = stackprinter.format()
    print(msg)
```

This raises a `ValueError: too many values to unpack` error because the downstream code expects the original `OrderedDict` structure but receives a string instead.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

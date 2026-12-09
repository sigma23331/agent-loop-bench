UnboundLocalError when using stackprinter.format()

#### Description

When calling `stackprinter.format()`, an `UnboundLocalError` is raised for the variable `assignments`. This appears to be related to variable scoping in the `get_vars` function.

#### Steps/Code to Reproduce

```python
import stackprinter

def test_basic_formatting():
    msg = stackprinter.format()
    print(msg)

test_basic_formatting()
```

This raises:
```
UnboundLocalError: local variable 'assignments' referenced before assignment
```

The same error occurs when trying to format exceptions:

```python
import stackprinter

try:
    raise Exception("test error")
except:
    msg = stackprinter.format()
    print(msg)
```

#### Expected Behavior

The `stackprinter.format()` function should return a formatted string representation of the current stack trace without raising an `UnboundLocalError`.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

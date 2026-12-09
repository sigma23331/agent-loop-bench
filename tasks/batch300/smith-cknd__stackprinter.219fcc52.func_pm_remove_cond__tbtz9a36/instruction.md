get_info function fails with UnboundLocalError when passed frame object

#### Description

When calling `stackprinter.format()` or other functions that use `get_info()` with a frame object, an `UnboundLocalError` is raised for the variable `frame`.

#### Steps/Code to Reproduce

```python
import stackprinter

# This will fail when get_info is called internally
msg = stackprinter.format()
print(msg)
```

The error occurs because the function tries to access the `frame` variable before it's defined when the input is a frame object rather than a traceback object.

#### Expected Behavior

The function should handle frame objects properly and return formatted stack information without errors.

#### Actual Behavior

```
UnboundLocalError: local variable 'frame' referenced before assignment
```

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

filter_edges function no longer validates orientation parameter

#### Description

The `filter_edges` function in `pdfplumber.utils.geometry` is not properly validating the `orientation` parameter anymore. Previously, it would raise a `ValueError` when an invalid orientation like `'x'` was passed, but now it silently accepts any value.

#### Steps/Code to Reproduce

```python
import pdfplumber.utils as utils

# This should raise ValueError but doesn't
try:
    result = utils.filter_edges([], 'x')
    print("No error raised - this is unexpected!")
except ValueError as e:
    print(f"Expected error: {e}")
```

The function should only accept `'v'`, `'h'`, or `None` as valid orientation values, but currently accepts any string without validation.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

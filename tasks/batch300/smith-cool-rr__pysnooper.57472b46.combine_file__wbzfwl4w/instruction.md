String truncation produces incorrect output when max_length is specified

#### Description

When using pysnooper with `max_variable_length` parameter, the string truncation logic produces garbled output where the beginning and end of strings are swapped.

#### Steps/Code to Reproduce

```python
import pysnooper
import io

@pysnooper.snoop(max_variable_length=20, color=False)
def test_function():
    long_string = "abcdefghijklmnopqrstuvwxyz"
    return long_string

string_io = io.StringIO()
with pysnooper.snoop(string_io, max_variable_length=20, color=False):
    result = test_function()

print("Result:", result)
print("Output:", string_io.getvalue())
```

Expected: The truncated string should show the beginning, then "...", then the end (e.g., "abcdefg...xyz")
Actual: The truncated string shows the end first, then "...", then the beginning

The issue also affects memory address normalization - addresses are being replaced with "0x0000" instead of being removed entirely, and the normalization logic is being applied in the wrong conditions.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

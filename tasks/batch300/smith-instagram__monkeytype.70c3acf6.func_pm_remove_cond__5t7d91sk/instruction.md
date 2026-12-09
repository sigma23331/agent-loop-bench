get_diff function returns empty string instead of actual diff

#### Description

The `get_diff` function in the CLI module is not working correctly and returns an empty string when there should be differences between stubs.

#### Steps/Code to Reproduce

```python
from monkeytype.cli import get_diff
from monkeytype.stubs import Stub

# Create two different stubs that should produce a diff
stub1 = Stub()
stub2 = Stub()
# ... populate stubs with different content ...

diff_result = get_diff(stub1, stub2, ignore_existing_annotations=True)
print(f"Diff result: '{diff_result}'")
# Expected: actual diff output showing differences
# Actual: empty string
```

The function should return a proper diff when there are differences between the stubs, but instead it's returning an empty string or just newlines.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

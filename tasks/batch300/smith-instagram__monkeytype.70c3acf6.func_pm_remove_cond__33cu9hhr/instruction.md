CallTraceRow equality comparison always returns NotImplemented

#### Description

When comparing CallTraceRow instances for equality, the comparison always returns `NotImplemented` instead of performing the actual comparison.

#### Steps/Code to Reproduce

```python
from monkeytype.encoding import CallTraceRow

# Create two identical CallTraceRow instances
row1 = CallTraceRow(
    module="test_module",
    qualname="test_func", 
    arg_types="int,str",
    return_type="bool",
    yield_type=None
)

row2 = CallTraceRow(
    module="test_module",
    qualname="test_func",
    arg_types="int,str", 
    return_type="bool",
    yield_type=None
)

# This should return True but returns NotImplemented
print(row1 == row2)  # Expected: True, Actual: NotImplemented

# This also affects operations that rely on equality
rows = [row1, row2]
print(len(set(rows)))  # Expected: 1, Actual: 2 (since equality fails)
```

The `__eq__` method in CallTraceRow currently just returns `NotImplemented` for all comparisons, making it impossible to properly compare instances or use them in sets/dictionaries where equality matters.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

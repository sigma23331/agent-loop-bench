# IceCream return value behavior is reversed for single vs multiple arguments

## Description
The IceCream debugger has a bug where the return value behavior for single arguments versus multiple arguments is reversed. This causes unexpected behavior when using the return values from `ic()` calls.

## Steps/Code to Reproduce
```python
from icecream import ic

# This works as expected
result1 = ic()
print(f"Result with no args: {result1}")  # None

# This returns a tuple instead of the single value
result2 = ic(1)
print(f"Result with single arg: {result2}")  # Returns (1,) instead of 1

# This returns the single value instead of a tuple
result3 = ic(1, 2, 3)
print(f"Result with multiple args: {result3}")  # Returns 1 instead of (1, 2, 3)
```

## Expected Results
- `ic()` should return `None`
- `ic(1)` should return `1` (the single value)
- `ic(1, 2, 3)` should return `(1, 2, 3)` (a tuple of all arguments)

## Actual Results
- `ic()` correctly returns `None`
- `ic(1)` incorrectly returns `(1,)` (a tuple with one element)
- `ic(1, 2, 3)` incorrectly returns `1` (just the first value)

This makes it difficult to use the return values from `ic()` calls in expressions, as the behavior is inconsistent with what would be expected.

## Versions
```
icecream: 2.1.3
Python: 3.10.16
```

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

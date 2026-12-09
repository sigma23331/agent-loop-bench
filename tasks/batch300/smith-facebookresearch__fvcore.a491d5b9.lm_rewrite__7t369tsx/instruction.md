# Transform.register_type fails when registering a function with incorrect signature

## Description

I'm trying to register a custom function to handle a specific data type with the `Transform.register_type` method, but it's not properly validating the function signature. When I register a function with an incorrect signature (wrong number of arguments), it accepts the function without any validation, which leads to errors later when the transform is applied.

## Expected behavior

The `register_type` method should validate that the registered function has the correct signature (takes exactly two arguments - the transform instance and the data to transform) and raise an error if the function doesn't meet this requirement.

## How to Reproduce

Here's a simple example that demonstrates the issue:

```python
from fvcore.transforms import transform as T

# Register a function with incorrect signature (only one argument)
T.Transform.register_type('test_type', lambda x: x + 1)

# Create a transform
transform = T.NoOpTransform()

# This will fail when called because the registered function doesn't accept
# the transform instance as the first argument
transform.apply_test_type(5)
```

In previous versions, this would raise an assertion error during registration, checking that the function has exactly two arguments. Now it accepts the function but fails when the transform is applied.

## Versions

- Python 3.10
- fvcore latest version

The issue appears to be in the `register_type` method in `fvcore/transforms/transform.py`, which no longer validates the function signature before registering it.

</START WRITING>

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

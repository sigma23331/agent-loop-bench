### Unexpected Behavior in Broadcasting Function

I encountered an issue with the `broadcast` function in the `autograd` library after a recent update. The function is supposed to ensure that arrays are broadcasted to match a target shape, but it seems to be causing unexpected behavior in certain operations.

#### Steps to Reproduce:

1. Create two numpy arrays, `x` and `target`, where `x` has a shape that should be broadcastable to `target`.
2. Use the `broadcast` function to attempt to broadcast `x` to the shape of `target`.
3. Perform operations that rely on the correct broadcasting of `x`.

#### Example:

```python
import autograd.numpy as anp

x = anp.array([1, 2, 3])
target = anp.array([[1, 2, 3], [4, 5, 6]])

# Attempt to broadcast x to the shape of target
broadcasted_x = broadcast(x, target)

# Perform an operation that should work with the broadcasted shape
result = anp.sum(broadcasted_x, axis=0)
```

#### Expected Result:

The `broadcast` function should correctly adjust the shape of `x` to match `target`, allowing subsequent operations to execute without errors.

#### Actual Result:

The function does not seem to handle certain broadcasting scenarios correctly, leading to assertion errors in operations that follow. This issue is particularly evident in tests involving binary operations and systematic tests.

This behavior was observed after the recent changes to the `broadcast` function, and it seems to affect multiple test cases related to broadcasting and binary operations. Further investigation is needed to pinpoint the exact cause and ensure the function behaves as expected across all scenarios.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

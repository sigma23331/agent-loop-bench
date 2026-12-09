### Issue: `value_and_grad` Functionality Regression

#### Description

After updating the `value_and_grad` function, it seems to have introduced a regression that affects its ability to handle certain types of input. Specifically, the function now raises a `TypeError` when attempting to unpack the results, which was not the case previously. This issue is particularly evident when using the function in scenarios where it should return both the value and the gradient of a given function.

#### Steps to Reproduce

1. Define a simple function, such as `fun = lambda x: np.sum(np.sin(x) ** 2)`.
2. Use `value_and_grad(fun)` to compute both the value and gradient.
3. Pass a random numpy array, e.g., `x = np.random.randn(5)`, to the wrapped function.
4. Attempt to unpack the result into two variables, expecting the function value and its gradient.

```python
import numpy as np
from autograd import value_and_grad

fun = lambda x: np.sum(np.sin(x) ** 2)
x = np.random.randn(5)

# This should return both the function value and its gradient
value, grad = value_and_grad(fun)(x)
```

#### Expected Behavior

The function should return a tuple containing the function value and its gradient without raising any errors.

#### Actual Behavior

A `TypeError` is raised, indicating that the function cannot unpack the non-iterable result. This suggests that the function is not returning the expected tuple format.

#### Additional Information

This issue seems to affect multiple test cases that rely on the `value_and_grad` function, particularly those that involve unpacking its results. The problem might be related to recent changes in the implementation of the function, which now uses a different approach to compute gradients. 

Please investigate this regression to ensure that `value_and_grad` behaves as expected across all use cases.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

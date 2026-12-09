### Bug in Gradient Calculation with `axis=None`

#### Description
Encountered an issue with the gradient calculation when using `axis=None` in the autograd library. The function does not behave as expected, leading to incorrect results.

#### Steps/Code to Reproduce
```python
import autograd.numpy as anp
from autograd import grad

def test_function(x):
    return anp.sum(x**2)

x = anp.array([[1.0, 2.0], [3.0, 4.0]])
gradient_function = grad(test_function)

# Attempt to compute gradient with axis=None
result = gradient_function(x, axis=None)
print("Gradient with axis=None:", result)
```

#### Expected Results
The gradient should be computed correctly across all axes, providing a valid result.

#### Actual Results
The function returns an array of zeros, which is not the expected behavior for a gradient calculation.

#### Additional Information
This issue seems to arise specifically when `axis=None` is used, as other axis specifications do not exhibit this problem.

#### Environment
- Python version: 3.10.16
- Autograd version: [version number]
- Operating System: Linux

Please investigate this issue as it affects the accuracy of gradient computations in multi-dimensional arrays.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

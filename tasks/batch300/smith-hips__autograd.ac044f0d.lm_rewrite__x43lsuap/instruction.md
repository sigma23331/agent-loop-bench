It seems there's an issue with the recent changes in the `make_vjp` function in `autograd/core.py`. After applying the patch, I encountered a `TypeError` when trying to unpack non-iterable objects. This error is affecting multiple functionalities, particularly when dealing with vector-Jacobian products.

To reproduce the issue, you can use the following example:

```python
import numpy as np
from autograd import grad

def example_function(x):
    return np.max(np.array([[x, x], [x, 0.5]]), axis=1)

# Attempt to compute the gradient
grad_example = grad(example_function)
grad_example(1.0)
```

This should raise a `TypeError` similar to the one observed in the test suite. The error seems to be related to the handling of the return values in the `make_vjp` function, which might not be correctly unpacking the expected outputs. 

This issue is critical as it affects the core functionality of computing gradients, which is a fundamental feature of the library. Further investigation is needed to ensure the function returns the expected iterable objects.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

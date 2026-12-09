Sorting Functionality Not Handling Multi-Dimensional Arrays

**Describe the bug & Reproduce**

I encountered an issue with the sorting functionality when working with multi-dimensional arrays. It seems that the gradient computation for sorting is not implemented for arrays with more than one dimension. This is causing an error when attempting to sort such arrays.

To reproduce the issue, you can use the following code snippet:

```python
import numpy as np
from autograd import grad

def sort_and_grad(x):
    return np.sort(x)

x = np.array([[3, 1, 2], [6, 5, 4]])
grad_sort = grad(sort_and_grad)
grad_sort(x)
```

This will raise a `NotImplementedError` indicating that the gradient of sort is not implemented for multi-dimensional arrays.

**Expected behavior**

The sorting function should handle multi-dimensional arrays without raising an error, and the gradient should be computed correctly.

**Environment info**

- OS: Ubuntu 20.04
- Python version: 3.10.16
- NumPy version: 1.23.0
- Autograd version: 1.4.0

This issue is critical for applications that rely on sorting operations within gradient computations. Any insights or fixes would be greatly appreciated!

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

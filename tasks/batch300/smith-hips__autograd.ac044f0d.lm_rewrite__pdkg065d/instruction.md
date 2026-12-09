### Issue with Convolution Operations in `autograd.scipy.signal`

#### Describe the problem

After a recent update, it seems that the convolution operations in `autograd.scipy.signal` are not functioning as expected. Specifically, when attempting to perform convolutions, errors are raised that prevent the operations from completing successfully.

#### Steps to Reproduce

Here's a minimal example to illustrate the issue:

```python
import numpy as np
from autograd.scipy.signal import convolve

# Define two sample arrays
A = np.array([[1, 2], [3, 4]])
B = np.array([[0, 1], [1, 0]])

# Attempt to perform a 2D convolution
result = convolve(A, B, mode='full')
print(result)
```

#### Expected Behavior

The convolution should complete without errors, returning a valid result array.

#### Actual Behavior

The code raises a `TypeError` or `ValueError`, indicating issues with the concatenation of lists or operand shapes during the convolution process.

#### Additional Context

This issue seems to be related to recent changes in the `parse_axes` function, which organizes axes for convolution operations. The errors suggest that there might be a problem with how axes are being parsed or utilized in the convolution calculations.

It would be helpful to review the recent changes to ensure that axes are correctly handled and that the convolution operations can proceed without errors.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

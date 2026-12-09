# Incorrect tensor dimension ordering in to_float_tensor function

## Description

Hi,

I've encountered an issue with the `to_float_tensor` function in `fvcore/transforms/transform_util.py`. The function is not correctly handling the tensor dimension ordering, which causes several tests to fail.

When I try to use the transform utilities with image data, I get incorrect results. The issue appears to be in how the dimensions are being permuted when converting from numpy arrays to PyTorch tensors.

Here's a simple reproduction case:

```python
import numpy as np
import torch
from fvcore.transforms.transform_util import to_float_tensor, to_numpy

# Create a simple 2D array (HxW)
array_HW = np.random.rand(10, 20)
tensor = to_float_tensor(array_HW)
# Convert back to numpy to check
array_back = to_numpy(tensor, array_HW.shape, array_HW.dtype)
# This should be True but fails
print(np.allclose(array_HW, array_back))

# Similarly with 3D arrays (HxWxC)
array_HWC = np.random.rand(10, 20, 3)
tensor = to_float_tensor(array_HWC)
array_back = to_numpy(tensor, array_HWC.shape, array_HWC.dtype)
# This also fails
print(np.allclose(array_HWC, array_back))
```

The issue affects several transforms that rely on this function, including `ScaleTransform` and `GridSampleTransform`. When applying these transforms to images, the resulting images have incorrect dimensions or values.

I believe the problem is in the dimension ordering when reshaping and permuting the tensors. The current implementation is not correctly preserving the expected PyTorch tensor format (NxCxHxW) when converting from numpy arrays with different shapes.

This is particularly problematic when working with image transformations where the correct dimension ordering is critical for proper scaling, cropping, and other operations.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

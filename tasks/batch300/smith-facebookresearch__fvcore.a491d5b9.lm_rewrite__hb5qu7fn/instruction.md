# c2_msra_fill initialization not working correctly

I've noticed that the `c2_msra_fill` function in `fvcore/nn/weight_init.py` is not initializing weights correctly. When trying to use it to initialize neural network layers, I'm getting unexpected weight distributions.

## Reproduction

Here's a simple example that demonstrates the issue:

```python
import torch
import torch.nn as nn
from fvcore.nn.weight_init import c2_msra_fill

# Create a simple Conv2d layer
conv = nn.Conv2d(in_channels=64, out_channels=128, kernel_size=3)

# Initialize with c2_msra_fill
c2_msra_fill(conv)

# Check the weight distribution
print(f"Weight mean: {conv.weight.mean().item()}")
print(f"Weight std: {conv.weight.std().item()}")
```

The standard deviation of the weights doesn't match what would be expected from the MSRAFill implementation in Caffe2. This is causing issues when trying to reproduce models that were originally trained with Caffe2 initialization.

## Expected behavior

The weights should be initialized using kaiming_normal_ with the correct parameters to match Caffe2's MSRAFill implementation. The standard deviation of the weights should follow the expected distribution based on the fan_out of the layer.

I believe the issue is related to the parameters being passed to `kaiming_normal_` in the implementation of `c2_msra_fill`.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

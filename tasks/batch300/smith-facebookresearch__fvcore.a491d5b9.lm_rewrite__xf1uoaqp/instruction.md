# smooth_l1_loss function fails with empty inputs

## Description

I've encountered an issue with the `smooth_l1_loss` function when using empty tensors as input. When I try to calculate the loss with empty tensors and reduction='mean', the function fails instead of returning 0.0 as expected.

## Steps to reproduce

```python
import torch
from fvcore.nn.smooth_l1_loss import smooth_l1_loss

# Create empty tensors
inputs = torch.empty([0, 10], dtype=torch.float32).requires_grad_()
targets = torch.empty([0, 10], dtype=torch.float32)

# Calculate loss with mean reduction
loss = smooth_l1_loss(inputs, targets, beta=0.5, reduction='mean')
```

## Expected behavior

The function should return a loss value of 0.0 when given empty tensors with reduction='mean', and the gradients should be properly calculated.

## Actual behavior

The function fails when given empty tensors. It seems that the implementation doesn't properly handle the case where the tensor has no elements (numel() == 0) when using mean reduction.

## Environment
- PyTorch version: 1.9.0
- Python version: 3.8
- OS: Ubuntu 20.04

This is important to fix because empty batches can occur in real-world scenarios, especially during the last batch of a dataset or when filtering samples.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

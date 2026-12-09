REGRESSION: matmul_flop_jit function fails with NameError

The matmul_flop_jit function in fvcore/nn/jit_handles.py is broken and raises an "Unbound local variable" error when trying to use matrix multiplication operations.

This affects any code that uses the flop counter with matrix multiplication operations, including torch.mm and torch.matmul.

```python
import torch
from fvcore.nn import FlopCountAnalysis

# Create a simple model that uses matrix multiplication
class MatmulNet(torch.nn.Module):
    def forward(self, x, y):
        return torch.matmul(x, y)

# Try to count flops
m, n, p = 20, 10, 100
model = MatmulNet()
x = torch.randn(m, n)
y = torch.randn(n, p)

# This will fail with NameError: name 'input_shapes' is not defined
flops = FlopCountAnalysis(model, (x, y))
```

The error occurs because the function tries to access the `input_shapes` variable before it's defined. This happens because the assertion statement was moved above the function docstring, causing the execution order to be incorrect.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

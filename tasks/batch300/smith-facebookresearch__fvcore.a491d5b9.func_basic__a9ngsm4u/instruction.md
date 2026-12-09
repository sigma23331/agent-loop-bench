[Bug]: `disable_warnings` in `JitModelAnalysis` has inverted behavior

### Bug summary

The `disable_warnings` method in `JitModelAnalysis` class has inverted behavior - it does the opposite of what it's supposed to do.

### Code for reproduction

```python
from fvcore.nn.jit_analysis import JitModelAnalysis
import torch

class SimpleModel(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.linear = torch.nn.Linear(10, 10)
    
    def forward(self, x):
        return self.linear(x)

model = SimpleModel()
inputs = (torch.randn(1, 10),)

# This should disable warnings but actually enables them
analyzer = JitModelAnalysis(model=model, inputs=inputs)
analyzer.unsupported_ops_warnings(enabled=False)
analyzer_copy = analyzer.copy()

# Check if warning settings are preserved
print(f"Original warning setting: {analyzer._enable_warn_unsupported_ops}")
print(f"Copy warning setting: {analyzer_copy._enable_warn_unsupported_ops}")

# This should return the analyzer object but returns None
result = analyzer.uncalled_modules_warnings(enabled=False)
print(f"Return value: {result}")
```

### Actual outcome

1. When calling `unsupported_ops_warnings(enabled=False)`, warnings are actually enabled
2. When calling `uncalled_modules_warnings(enabled=False)`, the method returns `None` instead of the analyzer object

### Expected outcome

1. When calling `unsupported_ops_warnings(enabled=False)`, warnings should be disabled
2. When calling `uncalled_modules_warnings(enabled=False)`, the method should return the analyzer object for method chaining

### Additional information

This bug breaks method chaining and causes unexpected behavior when trying to disable warnings.

### Python version

3.10.16

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

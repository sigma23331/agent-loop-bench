# parameter_count() function returns incorrect module parameter counts

## Description

I discovered an issue with the `parameter_count()` function in fvcore. It's not correctly aggregating parameter counts for modules and submodules.

Here's a simple reproduction:

```python
import torch
from torch import nn
from fvcore.nn import parameter_count

class SimpleModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.linear1 = nn.Linear(10, 20)
        self.linear2 = nn.Linear(20, 5)
    
    def forward(self, x):
        return self.linear2(self.linear1(x))

model = SimpleModel()
counts = parameter_count(model)

print(counts)
# Expected: counts for "", "linear1", "linear2" should each contain the correct parameter counts
# Actual: parameter counts for modules are incorrect, with duplicated counting
```

The issue appears to be in how the function aggregates parameter counts for modules. When examining the output, I noticed that parameters are being counted multiple times for parent modules, leading to inflated counts for module hierarchies.

This affects any code that relies on accurate parameter counts per module, including the model statistics printing functionality.

I think the issue is related to how the function iterates through named modules and parameters. The current implementation seems to be double-counting parameters when aggregating counts up the module hierarchy.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

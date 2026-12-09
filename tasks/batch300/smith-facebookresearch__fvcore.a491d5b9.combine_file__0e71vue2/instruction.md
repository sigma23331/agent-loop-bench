# Incorrect formatting of model statistics in print_model_statistics.py

### Description

I've noticed that the model statistics formatting in `print_model_statistics.py` is not working correctly. When trying to print model statistics, the output is completely wrong - numbers are negative, formatting is broken, and the indentation in the output is incorrect.

### How to Reproduce

Create a simple model and try to print its statistics:

```python
import torch
import torch.nn as nn
from fvcore.nn import FlopCountAnalysis
from fvcore.nn.print_model_statistics import flop_count_str, flop_count_table

# Create a simple model
model = nn.Sequential(
    nn.Conv2d(3, 16, 3, 1, 1),
    nn.ReLU(),
    nn.MaxPool2d(2),
    nn.Conv2d(16, 32, 3, 1, 1),
    nn.ReLU(),
    nn.Linear(32, 10)
)

# Create a dummy input
x = torch.randn(1, 3, 224, 224)

# Get flop count analysis
flops = FlopCountAnalysis(model, x)

# Try to print the statistics
print(flop_count_str(flops))
print(flop_count_table(flops))
```

### Expected behavior

The output should show properly formatted statistics with correct numbers, proper indentation, and readable formatting. Numbers should be positive and properly scaled (K, M, G, etc.).

### Actual behavior

The output shows negative numbers, incorrect formatting, and broken indentation. The hierarchy of modules is not displayed correctly, and the size formatting is completely wrong.

### Environment

- Python 3.8
- PyTorch 1.9.0
- fvcore latest version

### Additional context

This seems to be related to several issues in the formatting functions in `print_model_statistics.py`. The problem affects all the statistics printing functions including `flop_count_str`, `flop_count_table`, `model_stats_str`, and `model_stats_table`.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

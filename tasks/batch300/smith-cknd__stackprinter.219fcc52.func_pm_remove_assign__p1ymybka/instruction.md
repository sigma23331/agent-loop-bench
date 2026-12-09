NameError in source_inspection.py after variable cleanup

#### Description

Getting NameError exceptions when using stackprinter after some recent changes. Variables like `max_line_relative`, `tokens_by_line`, `line2names`, `source_map`, and `msg` are being referenced but not defined.

#### Steps/Code to Reproduce

```python
import stackprinter

# This should work but throws NameError
try:
    1/0
except:
    stackprinter.format()
```

The error occurs in the `annotate` function in `source_inspection.py` where several variables are used but no longer defined:

- `max_line_relative` is used in line but not calculated
- `tokens_by_line` is used but not initialized as defaultdict
- `line2names` is used but not initialized  
- `source_map` is used but not initialized
- `msg` variable is referenced in warnings.warn() but not defined

This breaks basic stackprinter functionality completely.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

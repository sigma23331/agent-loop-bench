IceCreamDebugger configuration parameters ignored when passed to configureOutput()

#### Description

When calling `configureOutput()` with `outputFunction` or `includeContext` parameters, the configuration changes are not applied. The debugger continues to use the default settings instead of the provided values.

#### Steps/Code to Reproduce

```python
from icecream import ic
import io

# Test outputFunction parameter
output_buffer = io.StringIO()
def custom_output(s):
    output_buffer.write(s)

ic.configureOutput(outputFunction=custom_output)
ic("test message")
print("Buffer contents:", repr(output_buffer.getvalue()))  # Expected: contains "test message", Actual: empty

# Test includeContext parameter  
ic.configureOutput(includeContext=True)
ic("another test")  # Expected: should show context info, Actual: no context shown
```

The `configureOutput()` method appears to accept these parameters but doesn't actually apply the configuration changes.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

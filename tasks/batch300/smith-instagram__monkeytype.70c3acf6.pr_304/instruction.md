Keyword-only arguments not traced correctly

#### Description

When tracing functions with keyword-only arguments, the tracer is not capturing the types of keyword-only parameters. Only regular positional arguments are being traced.

#### Steps/Code to Reproduce

```python
from monkeytype.tracing import trace_calls
from monkeytype.db.base import CallTraceLogger

def uses_kw_only_arg(a, *, b):
    return a + b

collector = CallTraceLogger()
with trace_calls(collector, max_typed_dict_size=0):
    uses_kw_only_arg(1, b=2)

print(collector.traces)
# Expected: [CallTrace(uses_kw_only_arg, {'a': int, 'b': int}, int)]
# Actual: [CallTrace(uses_kw_only_arg, {'a': int}, int)]
```

The keyword-only argument `b` is missing from the traced argument types, even though it was called with an integer value.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

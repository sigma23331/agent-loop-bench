CallTracer crashes with ZeroDivisionError when sample_rate is 0

#### Description

When `sample_rate` is set to 0, the CallTracer crashes with a `ZeroDivisionError` in the `handle_call` method.

#### Steps/Code to Reproduce

```python
from monkeytype.tracing import CallTracer
from monkeytype.db.base import CallTraceStore

def simple_function(x):
    return x + 1

# Create a tracer with sample_rate=0
store = CallTraceStore()
tracer = CallTracer(store, sample_rate=0)

# This will crash with ZeroDivisionError
tracer.handle_call(simple_function.__code__.co_frame)
```

The error occurs because `random.randrange(0)` is called when `sample_rate` is 0, but `randrange` requires a positive integer argument.

Expected behavior: When `sample_rate` is 0, the tracer should skip all calls (never sample anything).

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

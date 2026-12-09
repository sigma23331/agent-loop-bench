`get_shortish_repr` function breaks when exception occurs during repr generation

#### Description

The `get_shortish_repr` function in `utils.py` no longer handles exceptions properly when generating string representations of objects. When an exception occurs during `repr_function(item)`, the function crashes instead of returning a fallback representation.

#### Steps/Code to Reproduce

```python
import pysnooper
import io

class BadRepr:
    def __repr__(self):
        raise Exception("Repr failed!")

string_io = io.StringIO()

@pysnooper.snoop(string_io, color=False)
def test_function():
    bad_obj = BadRepr()
    return bad_obj

test_function()
```

This will raise an exception instead of gracefully handling the repr failure. Previously, the function would catch exceptions and return 'REPR FAILED' as a fallback.

The issue also affects the `truncate` function which now expects a `max_length` parameter but may receive `None`, causing a `TypeError` when trying to truncate strings.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

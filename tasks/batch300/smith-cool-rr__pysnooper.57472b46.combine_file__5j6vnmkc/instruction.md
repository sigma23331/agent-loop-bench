WritableStream subclass check broken after recent changes

#### Description

The `WritableStream.__subclasshook__` method is not working correctly. When checking if a class implements the writable stream interface, it's returning incorrect results.

#### Steps/Code to Reproduce

```python
import io
from pysnooper.utils import WritableStream

# This should return True but doesn't work properly
string_io = io.StringIO()
print(isinstance(string_io, WritableStream))

# The subclass hook seems to have inverted logic
class MyStream:
    def write(self, data):
        pass

print(isinstance(MyStream(), WritableStream))
```

The `isinstance` checks are failing when they should pass, causing issues with stream detection throughout the codebase.

Also noticed that string truncation behavior has changed - it's now truncating from the beginning instead of keeping both ends of long strings.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

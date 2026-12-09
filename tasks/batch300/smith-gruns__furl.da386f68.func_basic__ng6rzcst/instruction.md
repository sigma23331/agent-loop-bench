Query.params property returns list instead of expected object

#### Description

The `Query.params` property now returns a list instead of the expected object, breaking existing code that relies on the params being a mutable object with methods like `add()`, `set()`, etc.

#### Steps/Code to Reproduce

```python
from furl import furl

# Create a furl object with query parameters
f = furl('http://example.com?key=value')

# Try to access params - this should return the params object
params = f.query.params

# This will now fail because params is a list, not the expected object
params.add('new_key', 'new_value')
```

The above code raises:
```
AttributeError: 'list' object has no attribute 'add'
```

Expected behavior: `f.query.params` should return the params object that supports methods like `add()`, `set()`, `remove()`, etc., not a list copy.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

Query.remove() raises UnboundLocalError when removing single key

#### Description

When calling `Query.remove()` with a single key parameter, an `UnboundLocalError` is raised because the `items` variable is referenced before assignment.

#### Steps/Code to Reproduce

```python
from furl import furl

# Create a query with some parameters
f = furl.furl('http://example.com?a=1&b=2')

# Try to remove a single key - this should work but raises an error
f.query.remove('a')
```

The error occurs because the code tries to use the `items` variable in a loop before it's defined when removing a single key.

#### Expected Behavior

The method should successfully remove the specified key from the query parameters without raising an error.

#### Actual Behavior

```
UnboundLocalError: local variable 'items' referenced before assignment
```

This affects both `Query.remove()` and `Fragment.remove()` methods when called with a single parameter.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

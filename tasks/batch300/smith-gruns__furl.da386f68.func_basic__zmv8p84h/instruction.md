Fragment boolean evaluation broken when only path or query is set

#### Description

Fragment objects are not evaluating to True when they should. When a Fragment has either a path or a query (but not both), it incorrectly evaluates to False in boolean contexts.

#### Steps/Code to Reproduce

```python
import furl

# This should be True but evaluates to False
f = furl.Fragment()
f.path = 'sup'
print(bool(f))  # Expected: True, Actual: False

# This should also be True but evaluates to False  
f = furl.Fragment()
f.query = 'a=a'
print(bool(f))  # Expected: True, Actual: False

# Only when both are set does it work correctly
f = furl.Fragment()
f.path = 'sup'
f.query = 'a=a'
print(bool(f))  # Expected: True, Actual: True
```

The Fragment should evaluate to True if it has either a path OR a query, but currently it only evaluates to True when it has both a path AND a query.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

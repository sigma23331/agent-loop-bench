Fragment parsing logic inverted for query detection

#### Description

Fragment parsing is incorrectly identifying paths as queries and vice versa. When a fragment contains an equals sign, it should be treated as a query, but it's being treated as a path instead.

#### Steps/Code to Reproduce

```python
from furl import furl

# Fragment with equals sign should be parsed as query
f = furl()
f.fragment = 'key=value'
print(f.fragment.path)  # Expected: '', Actual: 'key=value'
print(f.fragment.query)  # Expected: 'key=value', Actual: ''

# Fragment without equals sign should be parsed as path  
f2 = furl()
f2.fragment = 'justpath'
print(f2.fragment.path)  # Expected: 'justpath', Actual: ''
print(f2.fragment.query)  # Expected: '', Actual: 'justpath'

# Two-part fragment with query-like second part
f3 = furl()
f3.fragment = 'path?key=value'
print(f3.fragment.path)  # Expected: 'path', Actual: 'path?key=value'
print(f3.fragment.query)  # Expected: 'key=value', Actual: ''
```

The fragment parsing logic appears to have the conditions backwards - fragments that look like queries are being treated as paths and fragments that look like paths are being treated as queries.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

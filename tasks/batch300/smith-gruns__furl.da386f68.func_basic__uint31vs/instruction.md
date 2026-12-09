Fragment path handling broken for absolute paths

When working with fragment paths that start with a forward slash, the fragment path composition interface incorrectly treats them as absolute paths, causing various operations to fail.

#### Steps/Code to Reproduce

```python
import furl

# Create a furl with a fragment containing an absolute path
f = furl.furl('http://example.com#/absolute/path')
print(f.fragment.path)  # Should work but fails

# Or try setting a fragment with absolute path
f = furl.furl('http://example.com')
f.fragment.path = '/absolute/path'
print(str(f))  # Should work but fails
```

The issue occurs when fragment paths start with `/` - the fragment path composition interface incorrectly identifies these as absolute paths and tries to handle them differently, leading to AttributeError exceptions.

This affects various fragment operations including:
- Setting fragment paths that start with `/`
- Accessing fragment path properties
- Fragment equality comparisons
- Fragment serialization

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

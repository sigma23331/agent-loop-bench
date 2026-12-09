Path.normalize() produces incorrect results after normalization

#### Description

When calling `normalize()` on a Path object, the resulting normalized path is incorrect and appears to be reversed or corrupted.

#### Steps/Code to Reproduce

```python
import furl

# Test basic path normalization
path = furl.Path('//')
normalized = path.normalize()
print(f"Original: '//'")
print(f"Expected: '/'") 
print(f"Actual: '{str(normalized)}'")

# Test with more complex paths
path2 = furl.Path('//a')
normalized2 = path2.normalize()
print(f"\nOriginal: '//a'")
print(f"Expected: '/a'")
print(f"Actual: '{str(normalized2)}'")

# Test directory path
path3 = furl.Path('//a/')
normalized3 = path3.normalize()
print(f"\nOriginal: '//a/'")
print(f"Expected: '/a/'")
print(f"Actual: '{str(normalized3)}'")
```

The normalize method should clean up double slashes and resolve relative path components, but instead it's producing garbled output that doesn't match the expected normalized paths.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

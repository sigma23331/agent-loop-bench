Cache key-value assignment reversed in _UnboundedCache

#### Description

The `_UnboundedCache` class has a bug where cache keys and values are being stored in reverse order. When setting cache entries, the value is being used as the key and the key is being used as the value.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Enable packrat parsing to use the cache
pp.ParserElement.enablePackrat()

# Create a simple parser that will use caching
word = pp.Word(pp.alphas)
expr = word + pp.Suppress(",") + word

# Parse some input - this should populate the cache
result1 = expr.parseString("hello,world")
print("First parse:", result1)

# Parse again - this should hit the cache but may behave unexpectedly
result2 = expr.parseString("hello,world") 
print("Second parse:", result2)
```

The issue manifests when the internal caching mechanism stores entries with swapped key-value pairs, potentially causing cache lookups to fail or return incorrect results.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

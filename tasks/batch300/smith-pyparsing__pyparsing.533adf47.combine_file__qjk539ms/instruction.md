OnlyOnce.reset() method doesn't work correctly

#### Description

The `OnlyOnce.reset()` method appears to have the opposite behavior - instead of allowing the parse action to be called again, it prevents it from being called at all.

#### Steps/Code to Reproduce

```python
from pyparsing import *

# Create a simple parser with OnlyOnce action
word = Word(alphas)
action = OnlyOnce(lambda t: print(f"Action called: {t}"))
word.set_parse_action(action)

# First parse should work
result1 = word.parse_string("hello")
print("First parse successful")

# Reset should allow calling again
action.reset()

# Second parse should work after reset, but doesn't
try:
    result2 = word.parse_string("world") 
    print("Second parse successful")
except Exception as e:
    print(f"Second parse failed: {e}")
```

Expected behavior: Both parses should succeed, with the action being called twice (once before reset, once after reset).

Actual behavior: The second parse fails after calling `reset()`, suggesting the reset method is doing the opposite of what it should do.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

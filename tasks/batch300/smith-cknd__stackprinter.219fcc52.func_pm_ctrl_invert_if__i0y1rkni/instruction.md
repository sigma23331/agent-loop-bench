Exception formatting broken for plaintext style

#### Description

When using `stackprinter.format()` with the default plaintext style, exception messages are not being formatted correctly. The function appears to be trying to access color scheme attributes even when plaintext formatting is requested.

#### Steps/Code to Reproduce

```python
import stackprinter

# This should work but raises AttributeError
try:
    raise Exception("test message")
except:
    msg = stackprinter.format()
    print(msg)

# Also fails with explicit None values
output = stackprinter.format((TypeError, None, None))
print(output)  # Should print "TypeError: None"
```

The code raises an `AttributeError` when trying to format exceptions in plaintext style, but works fine when using colored styles like `style='darkbg'`.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

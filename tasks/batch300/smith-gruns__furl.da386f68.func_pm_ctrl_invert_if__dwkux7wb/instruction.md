URL encoding breaks when using query_dont_quote parameter with boolean values

Description

When using the `tostr()` method with the `query_dont_quote` parameter, the URL encoding is incorrect when passing boolean values. The code is incorrectly interpreting the boolean values for `dont_quote`.

For example, when trying to use `query_dont_quote=True` to preserve special characters in a URL:

```python
from furl import furl

url = 'http://blast.off/?a+b=c+d&two%20tap=cat%20nap%24%21'
f = furl(url)

# This should preserve special characters but doesn't work correctly
result = f.tostr(query_dont_quote=True)
print(result)
```

The expected behavior is that `query_dont_quote=True` should preserve all characters in the safe charset, but instead it's treating `True` as if it were a string of characters to preserve.

Similarly, when using `query_dont_quote=False`, it's treating `False` as a string instead of a boolean flag.

This issue appears to be caused by a logic error in how the `dont_quote` parameter is interpreted in the URL encoding function.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

Variable name tokenization broken for attribute access

#### Description

When parsing source code with attribute access (e.g., `someobject.attribute`), the tokenizer incorrectly calculates name boundaries, causing variable inspection to fail.

#### Steps/Code to Reproduce

```python
import stackprinter

def test_function():
    someobject = type('obj', (), {'secretattribute': 'hidden'})()
    somevalue = 'spam'
    
    # This should work but fails to properly tokenize attribute access
    frame = stackprinter.format()
    print(frame)

test_function()
```

The issue manifests when trying to access variables with dot notation in stack traces. The tokenizer fails to properly identify where variable names end, leading to incorrect parsing of attribute access patterns.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

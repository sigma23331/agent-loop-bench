### Issue: AttributeError in Source.get_text_with_indentation

#### Summary
After updating the `get_text_with_indentation` method in the `Source` class, an `AttributeError` is raised when attempting to process certain nodes. This seems to occur when the method tries to access attributes of the `Source` object that are not present, leading to unexpected failures in various scenarios.

#### Reproduction Steps
The issue can be reproduced with the following script:

```python
from icecream import ic

def example_function():
    a = 1
    b = 2
    ic(a, b)

if __name__ == '__main__':
    example_function()
```

Running this script results in an error similar to the following:

```
Traceback (most recent call last):
  File "example.py", line 8, in <module>
    example_function()
  File "example.py", line 5, in example_function
    ic(a, b)
  File "/path/to/icecream/icecream.py", line 120, in get_text_with_indentation
    start_line, start_col = node.lineno, node.col_offset
AttributeError: 'NoneType' object has no attribute 'lineno'
```

#### Environment
- Python 3.10.16
- IceCream version: [version number]
- Operating System: [OS details]

#### Additional Information
This issue affects multiple test cases, particularly those involving multiline strings or complex expressions. The error seems to stem from the method's handling of nodes without proper line number attributes. A potential workaround is to ensure that the nodes being processed are not `None`, but this may not cover all edge cases.

#### Possible Workaround
As a temporary measure, ensure that the input to `ic()` does not include complex expressions or multiline strings until a fix is implemented.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

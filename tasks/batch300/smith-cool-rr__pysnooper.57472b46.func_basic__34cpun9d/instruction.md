# Incorrect indentation in nested function calls

## Description

I've found an issue with the indentation of the elapsed time output when using PySnooper with nested function calls. The indentation level is incorrect, which makes the output confusing to read.

## Steps to reproduce

Here's a simple example that demonstrates the issue:

```python
import pysnooper

@pysnooper.snoop()
def outer_function():
    inner_function()
    return "done"

@pysnooper.snoop()
def inner_function():
    x = 1 + 1
    return x

outer_function()
```

## Expected behavior

The elapsed time for the inner function should be indented one level deeper than the outer function, making it clear which elapsed time belongs to which function call.

## Actual behavior

The indentation for the elapsed time is incorrect. The elapsed time for the inner function appears at the same indentation level as the outer function, making it difficult to follow the execution flow.

For example, the output looks something like:

```
Starting var:.. 
Line 3     inner_function()
Elapsed time: 0:00:00.000123  # This should be indented more

Starting var:..
Line 8     x = 1 + 1
    x = 2
Line 9     return x
Elapsed time: 0:00:00.000045  # Indentation is wrong
```

This makes it hard to visually match the elapsed time with the corresponding function call, especially in more complex nested scenarios.

I'm using Python 3.10 with the latest version of PySnooper.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

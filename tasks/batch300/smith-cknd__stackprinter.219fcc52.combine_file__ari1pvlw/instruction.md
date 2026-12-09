# Bug: Incorrect formatting of values in stackprinter

## Bug summary

I've noticed that stackprinter is not correctly formatting values in error messages. The output is completely broken with incorrect indentation, truncation, and dictionary formatting.

## Code for reproduction

```python
import stackprinter

# Create a dictionary with some nested values
data = {
    'a': [1, 2, 3],
    'b': {'nested': 'value', 'another': 42},
    'c': 'some string value'
}

# Try to print a stack trace with this data
try:
    x = data['missing_key']
except:
    print(stackprinter.format())
```

## Actual outcome

The output is completely broken:
- Dictionary values are formatted incorrectly with prefix/postfix in wrong order
- Indentation is inconsistent
- String values have extra spaces
- Truncation doesn't work properly
- Nested values are not displayed correctly

## Expected outcome

A properly formatted stack trace with correct indentation, proper dictionary formatting, and appropriate truncation of values.

## Additional information

This seems to affect all types of values being formatted, but is especially noticeable with dictionaries and nested data structures.

## Operating system

Linux

## Python version

Python 3.10

## Installation

pip install stackprinter

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

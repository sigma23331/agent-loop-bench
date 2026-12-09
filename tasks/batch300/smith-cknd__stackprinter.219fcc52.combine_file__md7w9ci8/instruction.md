# Stackprinter fails to correctly handle frame references and exception info tuples

## Description

I've encountered an issue with stackprinter where it fails to correctly format stack frames and exception information. The problem appears to be related to how stackprinter determines the current frame and validates exception info tuples.

## Expected behavior

Stackprinter should correctly format:
- The current stack frame when no argument is provided
- Exception info tuples with the standard format (type, value, traceback)
- Special cases like (None, None, None) or (ExceptionType, None, None)

## How to Reproduce

Here's a simple script that demonstrates the issue:

```python
import stackprinter

# This should print the current frame but fails
print("Current frame:")
print(stackprinter.format())

# This should handle exception info but fails
try:
    1/0
except:
    import sys
    exc_info = sys.exc_info()
    print("\nException info:")
    print(stackprinter.format(exc_info))

# These special cases also fail
print("\nNone tuple:")
print(stackprinter.format((None, None, None)))

print("\nType with None value:")
print(stackprinter.format((ValueError, None, None)))
```

When running this script, instead of getting properly formatted output, you'll get errors like:

```
ValueError: Can't format this object as an exception: (None, None, None)
```

Or the frame reference will be incorrect, showing a different part of the call stack than expected.

## Additional Information

I've traced the issue to two parts of the code:
1. The frame reference calculation in `_guess_thing` which determines which frame to use when no argument is provided
2. The exception info validation in `_is_exc_info` which checks if a tuple represents valid exception information

This is causing problems with basic usage patterns that should work correctly.

<END WRITING>

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

Date conversion parse action returns None instead of raising ParseException

#### Description

When using `pyparsing_common.convert_to_date()` with invalid date strings, the parse action silently returns `None` instead of raising a `ParseException` as expected. This causes date parsing to fail silently rather than providing proper error handling.

#### Steps/Code to Reproduce

```python
from pyparsing import pyparsing_common as ppc
from pyparsing import Literal

# Create a simple date parser with conversion
date_parser = Literal("2023-13-45").addParseAction(ppc.convert_to_date())

# This should raise a ParseException but returns None instead
try:
    result = date_parser.parseString("2023-13-45")
    print(f"Result: {result}")  # Shows [None] instead of raising exception
except Exception as e:
    print(f"Exception: {e}")
```

The expected behavior is that invalid dates should raise a `ParseException`, but instead the conversion function returns `None` when `datetime.strptime()` fails with a `ValueError`.

Additionally, there seems to be an issue with the default date format and token indexing that affects proper date parsing functionality.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

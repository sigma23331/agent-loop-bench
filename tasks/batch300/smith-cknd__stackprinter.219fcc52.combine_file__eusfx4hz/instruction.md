String formatting functions produce unexpected output with extra spaces and empty strings

#### Description

The `safe_str` and `truncate` functions in the prettyprinting module are producing unexpected output. String representations now include trailing spaces, and truncation behavior has changed to return empty strings in certain cases.

#### Steps/Code to Reproduce

```python
import stackprinter

# This will show the issue when stackprinter formats output
msg = stackprinter.format()
print(repr(msg))
```

The formatted output contains unexpected trailing spaces and truncated strings appear as empty rather than showing the expected content.

#### Expected vs Actual Behavior

Expected: Clean string representations without trailing spaces, proper truncation with ellipsis
Actual: String representations have trailing spaces, truncation returns empty strings when it shouldn't

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

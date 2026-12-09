Testing utilities broken after recent changes

#### Description

The testing utilities in pyparsing are not working correctly. When running unit tests, many assertions are failing unexpectedly. The `assertRunTestResults` method seems to be expecting test failures when tests should pass, and the `assertParseResultsEquals` method has incorrect parameter ordering.

#### Steps/Code to Reproduce

```python
from pyparsing import *
from pyparsing.testing import pyparsing_test

# Simple test case that should pass
expr = Literal("hello")
test_results = expr.runTests("hello")

# This should work but fails
test_case = pyparsing_test()
test_case.assertRunTestResults(test_results)
```

The testing framework appears to be inverting success/failure expectations and has parameter ordering issues in the assertion methods.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

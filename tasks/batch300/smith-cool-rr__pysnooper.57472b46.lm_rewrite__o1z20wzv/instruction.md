### Issue: Unexpected Behavior with Function Wrapping in Pysnooper

I've encountered an issue with the recent changes in the `pysnooper` library, specifically related to the function wrapping mechanism. After applying the latest patch, several functionalities that previously worked as expected are now failing.

### Description

The problem arises when using the `@pysnooper.snoop` decorator on various functions, including those with complex structures like lambda functions, classes with slots, and functions with multiple decorators. The expected behavior is that the snooping should capture and log the function's execution details without altering the function's output or causing any exceptions.

### Reproduction Steps

Here's a minimal example to reproduce the issue:

```python
import pysnooper
import io

# Example function with a lambda
@pysnooper.snoop(io.StringIO(), color=False)
def example_function(x):
    return (lambda y: y ** 2)(x)

result = example_function(7)
print(result)  # Expected: 49
```

### Current Behavior

- The function execution is interrupted, and the expected output is not returned.
- In some cases, the function raises unexpected exceptions or returns incorrect results.

### Expected Behavior

- The function should execute normally, with the snooping capturing the execution details without affecting the function's output.
- The output should match the expected result, e.g., `49` for the example above.

### Additional Information

This issue seems to affect a wide range of test cases, including those involving complex decorators and class methods. It appears that the new wrapping logic might be interfering with the function's normal execution flow.

Any insights or fixes would be greatly appreciated!

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

Generator behavior broken when sending exceptions

Description

I found an issue with generators when using PySnooper. When trying to send exceptions to a generator, it's not working as expected.

Consider the following code:

```python
def my_generator():
    try:
        x1 = (yield 0)
        x2 = 'foo'
        x3 = (yield 2)
        return
    except Exception as e:
        print(f"Caught exception: {e}")
        yield f"Error handled: {e}"

# Usage
gen = my_generator()
first_value = next(gen)  # Get 0
print(f"First value: {first_value}")

second_value = gen.send('hello')  # Send 'hello', get 2
print(f"Second value: {second_value}")

# This should throw an exception into the generator
try:
    result = gen.throw(ValueError("Test exception"))
    print(f"Result after throw: {result}")
except StopIteration:
    print("Generator stopped")
```

Expected behavior:
- The exception should be thrown into the generator
- The generator should catch it and yield "Error handled: Test exception"

Actual behavior:
- The exception is not properly thrown into the generator
- Instead, it seems like the exception is being sent as a normal value
- This causes a TypeError since exceptions must be derived from BaseException

This appears to be a regression in the generator handling code. The issue happens when trying to use the throw() method on a generator object.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

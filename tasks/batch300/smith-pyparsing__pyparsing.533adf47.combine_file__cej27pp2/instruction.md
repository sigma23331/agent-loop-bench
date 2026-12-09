ParseBaseException string representation returns method object instead of string

#### Description

When converting a ParseBaseException to string, the exception returns a method object instead of the formatted message string.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Create a simple parser that will fail
parser = pp.Word(pp.alphas)

try:
    parser.parse_string("123")
except pp.ParseException as e:
    print(f"Exception as string: {str(e)}")
    print(f"Type of str(e): {type(str(e))}")
```

Expected output should be a formatted error message string, but instead returns something like:
```
Exception as string: <bound method ParseBaseException.formatted_message of ParseException...>
Type of str(e): <class 'str'>
```

The string representation should show the actual error message with location information, not a method reference.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

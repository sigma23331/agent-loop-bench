ParseException constructor arguments swapped causing incorrect error reporting

#### Description

When creating ParseException instances, the constructor arguments appear to be getting mixed up, causing incorrect error location reporting and message handling.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Simple grammar that should fail at position 1
testGrammar = pp.Literal('A') | pp.Literal('B') + pp.Literal('C') | pp.Literal('E')

try:
    testGrammar.parseString('BD', parseAll=True)
except pp.ParseException as pe:
    print(f"Parse string: {pe.pstr}")
    print(f"Error location: {pe.loc}")
    print(f"Error message: {pe.msg}")
    print(f"Full exception: {pe}")
```

Expected behavior: The error location should be 1 (where 'D' is found instead of expected 'C'), and the parse string should be 'BD'.

Actual behavior: The error location and other exception attributes are incorrect, making it difficult to properly handle parsing errors and provide meaningful error messages to users.

This affects any code that relies on ParseException attributes for error handling, debugging, or user feedback.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

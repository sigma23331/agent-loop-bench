Function stub line length calculation off by one

#### Description

When generating function stubs, the line length calculation for signature rendering appears to be off by one character, causing signatures to be formatted incorrectly when they approach the line length limit.

#### Steps/Code to Reproduce

```python
from monkeytype.stubs import FunctionStub
from inspect import signature

def very_long_function_name_that_approaches_line_limit(param1, param2, param3):
    pass

stub = FunctionStub(
    name="very_long_function_name_that_approaches_line_limit",
    signature=signature(very_long_function_name_that_approaches_line_limit),
    is_async=False
)

print(stub.render())
```

The rendered output doesn't properly account for the exact character count when determining how much space is available for the signature portion, leading to formatting issues when function names and signatures are close to the 120 character limit.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

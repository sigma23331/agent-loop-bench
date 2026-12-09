TypeError when generating stubs for classmethods

#### Description

When generating stubs for classmethods, MonkeyType raises a `TypeError: unsupported operand type(s) for -: 'str' and 'str'` error. This appears to affect the rendering of function stubs that have `FunctionKind.CLASS`.

#### Steps/Code to Reproduce

```python
from monkeytype.stubs import FunctionStub, FunctionKind

# Create a classmethod stub
stub = FunctionStub(
    name="my_classmethod",
    signature="def my_classmethod(cls) -> None: ...",
    kind=FunctionKind.CLASS
)

# This will raise TypeError
stub.render()
```

The error occurs when trying to render any stub that contains classmethods, affecting the generation of complete stub files.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

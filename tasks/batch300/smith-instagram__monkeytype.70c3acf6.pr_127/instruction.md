Missing import causes NameError when generating stubs

#### Description

When trying to generate stubs or use various CLI commands, getting a `NameError: name 'is_forward_ref' is not defined` error. This appears to be affecting multiple functions that rely on the `is_forward_ref` utility function.

#### Steps/Code to Reproduce

```python
from monkeytype.stubs import render_annotation
from monkeytype.compat import make_forward_ref

# This should work but raises NameError
annotation = make_forward_ref('Foo')
result = render_annotation(annotation)
```

The error also occurs when using CLI commands like:
```bash
monkeytype stub some_module
monkeytype apply some_module
```

#### Error Output

```
NameError: name 'is_forward_ref' is not defined
```

This error appears in multiple places including stub generation, annotation rendering, and CLI operations. The `is_forward_ref` function seems to be referenced but not imported in the stubs module.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

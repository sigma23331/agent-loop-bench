NameError when using config path without parentheses

When specifying a monkeytype config path without the `()` suffix, the CLI fails with a `NameError: name 'should_call' is not defined`.

#### Steps to Reproduce

```python
# Create a simple config file (config.py)
from monkeytype import Config

class MyConfig(Config):
    pass

# Try to use it without () suffix
# monkeytype run --config config:MyConfig some_script.py
```

This results in:
```
NameError: name 'should_call' is not defined
```

The issue occurs when the config path doesn't end with `()` - the variable `should_call` is referenced but never initialized in that code path.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

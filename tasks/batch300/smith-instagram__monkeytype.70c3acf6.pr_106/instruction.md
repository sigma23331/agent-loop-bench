`monkeytype list-modules` prints error message to stderr when no modules found

#### Description

When running `monkeytype list-modules` on an empty trace store, the command now prints an error message to stderr instead of silently outputting nothing. This breaks existing behavior where the command would just print an empty line to stdout.

#### Steps/Code to Reproduce

```python
import tempfile
import os
from monkeytype import cli
from monkeytype.config import DefaultConfig
from io import StringIO

# Create empty database file
with tempfile.NamedTemporaryFile(delete=False) as db_file:
    db_path = db_file.name

stdout = StringIO()
stderr = StringIO()

# Set up environment to use empty database
with mock.patch.dict(os.environ, {DefaultConfig.DB_PATH_VAR: db_path}):
    ret = cli.main(['list-modules'], stdout, stderr)

print(f"stdout: '{stdout.getvalue()}'")
print(f"stderr: '{stderr.getvalue()}'")
print(f"return code: {ret}")
```

Expected output:
```
stdout: '
'
stderr: ''
return code: 0
```

Actual output now includes error message in stderr instead of empty stderr.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

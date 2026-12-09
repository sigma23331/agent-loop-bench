Python 3.9 support [AttributeError: __qualname__]
When using MonkeyType with Python 3.9, I'm getting tons of error messages like
```
[...]
  File "/path/to/site-packages/monkeytype/encoding.py", line 82, in type_to_dict
    qualname = typ.__qualname__
  File "/usr/lib/python3.9/typing.py", line 640, in __getattr__
    raise AttributeError(attr)
AttributeError: __qualname__
```

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

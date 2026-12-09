# Frame inspection fails to properly identify variable assignments

## Description

When using the frame inspection functionality, the code fails to properly identify variable assignments in certain cases. This appears to be related to the recent changes in the `match()` function in `utils.py`.

The issue occurs because the updated `match()` function now uses string containment checking (`pattern in string`) instead of regular expression matching (`re.search(pattern, string)`). This change affects how variable names are matched during frame inspection.

For example, with the following code:

```python
def some_function():
    somevalue = 'spam'
    supersecretthings = 'confidential'
    someobject.secretattribute = 'hidden'
    
    # When inspecting this frame, the assignments dictionary should contain:
    # {'somevalue': 'spam', 'supersecretthings': CensoredVariable, 'someobject.secretattribute': CensoredVariable}
```

The frame inspection fails to correctly identify these assignments, particularly when dealing with censored variables or attributes.

This regression affects any code that relies on the frame inspection functionality to analyze variable assignments within a stack frame.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

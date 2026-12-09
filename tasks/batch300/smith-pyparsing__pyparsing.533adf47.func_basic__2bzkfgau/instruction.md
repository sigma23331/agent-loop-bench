condition_as_parse_action returns wrong type and has incorrect parameter order

#### Description

When using `condition_as_parse_action`, the function returns a string instead of a parse action function, and the condition function receives parameters in the wrong order.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

def my_condition(s, l, t):
    return len(t) > 0

# Create a simple parser with a condition
word = pp.Word(pp.alphas)
conditional_word = word.addCondition(my_condition, "word must not be empty")

# Try to parse something
test_string = "hello"
result = conditional_word.parseString(test_string)
```

This should work but instead raises a TypeError because the condition function is being called with parameters in the wrong order (s, t, l instead of s, l, t) and the parse action is returning a string instead of a callable function.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

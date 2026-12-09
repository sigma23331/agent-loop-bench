Unicode printables property returns whitespace characters instead of non-whitespace

#### Description

The `printables` property in the unicode_set class is returning whitespace characters instead of non-whitespace characters. This affects parsing when using unicode character sets.

#### Steps/Code to Reproduce

```python
from pyparsing.unicode import pyparsing_unicode

# Check what printables contains
printables = pyparsing_unicode.printables
print("First 10 printable chars:", repr(printables[:10]))

# This should contain non-whitespace characters but contains spaces/tabs/newlines instead
has_space = ' ' in printables
has_tab = '\t' in printables  
has_newline = '\n' in printables

print(f"Contains space: {has_space}")
print(f"Contains tab: {has_tab}")
print(f"Contains newline: {has_newline}")

# Expected: printables should NOT contain whitespace characters
# Actual: printables contains whitespace characters
```

Also affects identifier parsing:

```python
from pyparsing.unicode import pyparsing_unicode

# This creates a Word parser with swapped arguments
identifier = pyparsing_unicode.identifier()
test_string = "hello123"

try:
    result = identifier.parseString(test_string)
    print("Parsed:", result)
except Exception as e:
    print("Parse failed:", e)
```

The issue appears to be that the filtering logic is inverted - it's including whitespace instead of excluding it.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

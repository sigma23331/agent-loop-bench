Source annotation missing whitespace and non-token content

#### Description

When annotating source code, whitespace and other non-token content between tokens is being omitted from the output. This causes the reconstructed source lines to not match the original source.

#### Steps/Code to Reproduce

```python
import stackprinter.source_inspection as si

# Example source with whitespace and comments
source_lines = [
    "def foo():  # comment",
    "    x = 1 + 2",
    "    return x"
]

source_map, _, _, _, _ = si.annotate(source_lines, 0, 1)

# Check if reconstructed line matches original
for k, (original_line, parsed_line) in enumerate(zip(source_lines, source_map.values())):
    reconstructed = ''.join([snippet for snippet, ttype in parsed_line])
    print(f"Original:      '{original_line}'")
    print(f"Reconstructed: '{reconstructed}'")
    print(f"Match: {reconstructed == original_line}")
    print()
```

The reconstructed lines are missing spaces, comments, and other content that appears between tokens, causing them to not match the original source lines.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

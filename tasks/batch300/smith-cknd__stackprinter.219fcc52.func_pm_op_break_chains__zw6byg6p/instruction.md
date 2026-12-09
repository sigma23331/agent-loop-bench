Head lines calculation incorrect when head_e is present

#### Description

The `annotate` function in `source_inspection.py` is not correctly calculating the `head_lines` range when both `head_s` and `head_e` are present. The current implementation ignores `head_e` and only uses `head_s`, resulting in an incomplete range.

#### Steps/Code to Reproduce

```python
import stackprinter.source_inspection as si

# Sample source lines
sourcelines = [
    "def example():",
    "    # comment 1", 
    "    # comment 2",
    "    # comment 3", 
    "    # comment 4",
    "    x = 1",
    "    return x"
]

line_offset = 23
source_map, line2names, name2lines, head_lns, lineno = si.annotate(sourcelines, line_offset, 42)

print("Expected head_lines:", [k + line_offset for k in [4, 5, 6, 7]])
print("Actual head_lines:", head_lns)
```

Expected output:
```
Expected head_lines: [27, 28, 29, 30]
Actual head_lines: [27, 28, 29, 30]
```

Actual output:
```
Expected head_lines: [27, 28, 29, 30]
Actual head_lines: [27]
```

The function should return a range from `head_s` to `head_e` (inclusive) but currently only returns the first line.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

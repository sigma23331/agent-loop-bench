Located expression returns incorrect location information and transforms values unexpectedly

#### Description

The `Located` class is not working correctly - it's returning wrong location information and unexpectedly transforming parsed values. When using `Located` to wrap expressions, the start and end positions are swapped, and string values are being converted to uppercase without any explicit transformation.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Simple test case
samplestr = 'DOB 10-10-2010;more garbage;ID PARI12345678  ;more garbage'
id_ref = pp.Located('ID' + pp.Word(pp.alphanums, exact=12)('id'))
res = id_ref.searchString(samplestr)[0]

print("Result:", res)
print("Start position:", res.locn_start)  
print("End position:", res.locn_end)
print("Value:", res.value)
print("Extracted text:", samplestr[res.locn_start:res.locn_end])

# Expected: locn_start=28, locn_end=43, value should contain original case
# Actual: positions are swapped and value is uppercased
```

#### Expected vs Actual Behavior

Expected:
- `locn_start` should be 28 (start of "ID PARI12345678")  
- `locn_end` should be 43 (end of "ID PARI12345678")
- `value` should preserve original case of parsed text

Actual:
- `locn_start` and `locn_end` positions are swapped
- String values in `value` are being converted to uppercase
- Location extraction using the returned positions gives incorrect text

This affects any code that relies on `Located` for position tracking or expects the original parsed values to be preserved.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.

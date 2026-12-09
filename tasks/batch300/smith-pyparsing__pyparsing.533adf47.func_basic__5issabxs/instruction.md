ParseResults indexing returns wrong values when accessing named results

#### Description

When accessing named results from ParseResults using string keys, the wrong values are being returned. This affects any code that relies on named result access patterns.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Simple example showing the issue
integer = pp.Word(pp.nums)
ipAddress = pp.Combine(integer + '.' + integer + '.' + integer + '.' + integer)
tdStart = pp.Suppress('<td>')
tdEnd = pp.Suppress('</td>')
timeServerPattern = tdStart + ipAddress('ipAddr') + tdEnd + tdStart + pp.CharsNotIn('<')('loc') + tdEnd

testdata = '<td>129.6.15.28</td><td>NIST, Gaithersburg, Maryland</td>'
result = timeServerPattern.parseString(testdata)

print("Expected ipAddr:", "129.6.15.28")
print("Actual ipAddr:", result['ipAddr'])
print("Expected loc:", "NIST, Gaithersburg, Maryland")  
print("Actual loc:", result['loc'])
```

The named results are returning unexpected values instead of the parsed content that should be associated with those names.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
